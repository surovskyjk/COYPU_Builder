"""Derived parallel tracks (ADR 0015 §8, D4): a track at a spacing from a reference design, regenerated
from it.

The derived track is an `AlignmentDesign` of its own, built from the reference's PIs:

- **The tangent polygon.** Each reference straight is offset by s·d along its left normal (s = +1 left of the
  direction of travel, −1 right). The derived PIs are the intersections of consecutive offset straights: an
  inner PI moves along its angle bisector by d / cos(D/2). The end points move by s·d along the normal of
  their straight.
- **Concentric arcs.** A curve's arc keeps the reference arc's centre. On the inside of the curve its radius
  is R − (d + e), on the outside R + (d + e), where e is the widening the rule gives for R. So the spacing
  is d + e in the arc.
- **Transitions.** The centres coincide when R′ + p′ = R + p ∓ d, p being a transition's shift
  (`pi_solver.shift_and_offset`): p′ = p + e on the inside and p′ = p − e on the outside. Each transition
  keeps its kind, and its length L′ is solved from that shift by a bracketed scalar solve, entry and exit
  independently. A shift no length can give is refused at its PI.
- **Profile.** Each reference VPI is placed at its projected station (the station of the point on the derived
  track nearest to the reference VPI's position) with the reference's height. Each vertical curve's begin
  and end are projected too, and the derived curve is the longest symmetric curve about its projected VPI
  that stays within them: its length is twice the shorter projected half, its radius that length over the
  derived grade change, and its kind is kept. So the projected curves keep the reference curves' order and
  never overlap. Chainage breaks are projected like VPIs.
- **Cant.** The cant of each curve is copied; a ramp that follows its transition still follows it, and an
  explicit ramp length is scaled with its transition. The rule may override the cant of a curve.

`regenerate` rebuilds a derived track after its reference changed, and reports the derived track's own changed
span and Δ (ADR 0015 §6). Everything is pure: no I/O, no protocol types.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Final

import numpy as np

from coypu_design.alignment import pi_solver
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    EditResult,
    EditSpan,
    Evaluation,
    Infeasible,
    Issue,
    TransitionSpec,
    _build_horizontal,
    _cant_windows,
    _extend_to_ends,
    _finish,
    _first_straight,
    _Horizontal,
    _profile_extent,
    _ramp_shapes,
    _Unit,
    _unit_range,
    _vertex_station,
    curve_stations,
    evaluate_full,
)
from coypu_design.message_keys import MESSAGES
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cubic_parabola import arc_length_from_projected
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.lrs import project_xy
from coypu_kernel.messages import keyed, said

LEFT: Final = 1
RIGHT: Final = -1
SHIFT_TOL_M: Final = 1e-12
"""The bracketed solve of a transition length stops when its shift is this close to the target (the contract
asks for 1e-9 m; the tighter tolerance keeps the centres within 1e-9 m at small deflections too)."""
_SOLVE_STEPS: Final = 200
STATION_TOL_M: Final = 1e-9
"""A regenerated VPI or chainage break keeps its mapped station when its projected one is this close."""
RADIUS_REL_TOL: Final = 1e-9
"""A regenerated VPI that keeps its station keeps its vertical radius too when the new one differs by at most
this fraction: the curve's projected begin and end move by rounding alone where the track did not change."""
GEOMETRY_TOL_M: Final = 1e-9
HEADING_TOL_RAD: Final = 1e-12
CURVATURE_TOL: Final = 1e-12
"""A regenerated element is the same as before within these (metres, radians, 1/m): a derived PI that moves
along an unchanged offset straight changes that straight by rounding alone."""
_PROJECT_CHUNK: Final = 256
"""Points projected per call: `project_xy` compares each point with every coarse sample of the track."""
_CUBIC_TURN_CAP_RAD: Final = 1.4
OVERRIDES_SENTENCE: Final = said(MESSAGES, "design.parallel.overrides")
EXTENT_MIN_M: Final = 50.0
"""The shortest extent a partial derived track covers (T-244, contract 3)."""
TANGENT_MARGIN_M: Final = 1.0
"""An end of an extent lies at least this far from its straight's tangent points (T-244, contract 2)."""


@dataclass(frozen=True)
class WideningRow:
    """Widening `e_m` for the curves whose reference radius is at most `max_radius_m`."""

    max_radius_m: float
    e_m: float

    def __post_init__(self):
        object.__setattr__(self, "max_radius_m", float(self.max_radius_m))
        object.__setattr__(self, "e_m", float(self.e_m))
        if not (math.isfinite(self.max_radius_m) and self.max_radius_m > 0.0):
            raise ValueError(f"a widening row's radius of {self.max_radius_m:g} m is not a positive radius")
        if not (math.isfinite(self.e_m) and self.e_m >= 0.0):
            raise ValueError(f"a widening of {self.e_m:g} m is not a finite non-negative length")


@dataclass(frozen=True)
class SpacingOverride:
    """A spacing `d` of its own over the reference stations [station_from, station_to]."""

    station_from: float
    station_to: float
    d: float

    def __post_init__(self):
        for name in ("station_from", "station_to", "d"):
            object.__setattr__(self, name, float(getattr(self, name)))


@dataclass(frozen=True)
class CantOverride:
    """The derived track's own cant at the curve of PI `pi_index`, in place of the reference's."""

    pi_index: int
    cant_mm: float

    def __post_init__(self):
        object.__setattr__(self, "pi_index", int(self.pi_index))
        object.__setattr__(self, "cant_mm", float(self.cant_mm))


@dataclass(frozen=True)
class SpacingRule:
    """How far a derived track lies from its reference: `d` on straights, plus the widening of the first row
    (by ascending `max_radius_m`) whose radius is at least the curve's. `overrides` are station ranges with
    their own spacing; `cant` overrides the copied cant per curve."""

    d: float
    widening: tuple[WideningRow, ...] = ()
    overrides: tuple[SpacingOverride, ...] = ()
    cant: tuple[CantOverride, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "d", float(self.d))
        object.__setattr__(self, "widening", tuple(self.widening))
        object.__setattr__(self, "overrides", tuple(self.overrides))
        object.__setattr__(self, "cant", tuple(self.cant))
        if not (math.isfinite(self.d) and self.d > 0.0):
            raise ValueError(f"a spacing of {self.d:g} m is not a positive length")
        radii = [row.max_radius_m for row in self.widening]
        if len(set(radii)) != len(radii):
            raise ValueError("two widening rows have the same radius")
        indices = [item.pi_index for item in self.cant]
        if len(set(indices)) != len(indices):
            raise ValueError("the cant of one curve is overridden twice")

    def widening_at(self, radius: float) -> float:
        """e for a curve of reference radius `radius`: the row with the smallest `max_radius_m` ≥ R, else
        0."""
        rows = sorted(
            (row for row in self.widening if row.max_radius_m >= radius), key=lambda r: r.max_radius_m
        )
        return rows[0].e_m if rows else 0.0


@dataclass(frozen=True)
class ParallelExtent:
    """The reference stations [station_from, station_to] a partial derived track covers (T-244). Both ends
    lie on reference straights; `derive_parallel_full` refuses an extent that does not."""

    station_from: float
    station_to: float

    def __post_init__(self):
        object.__setattr__(self, "station_from", float(self.station_from))
        object.__setattr__(self, "station_to", float(self.station_to))


@dataclass(frozen=True)
class DerivedTrack:
    """What a derived track keeps beside its design: its reference, its side and its spacing rule. `reference`
    names the reference in its variant (the server keeps the reference row's lineage there, so a copy of both
    in another variant points at the copy). `extent` cuts the track to a station range of the reference; None
    is the whole length (T-244)."""

    reference: str
    side: int
    rule: SpacingRule
    extent: ParallelExtent | None = None

    def __post_init__(self):
        check_side(self.side)


def check_side(side: int) -> None:
    if side not in (LEFT, RIGHT):
        raise ValueError(f"the side of a derived track is +1 (left) or -1 (right), not {side!r}")


def _amount(rule: SpacingRule, e: float) -> dict[str, Any]:
    """What asks for the offset, as the fields of a sentence: the widening of a curve, or the spacing."""
    return {"by": "widening", "amount": e} if e > 0.0 else {"by": "spacing", "amount": rule.d}


def _prefixed(issues, rule: SpacingRule, side: int) -> tuple[Issue, ...]:
    """The issues of a derived track, each naming the track before its own sentence and key."""
    track = {"track_d": rule.d, "track_side": "left" if side == LEFT else "right"}
    return tuple(
        replace(
            item,
            sentence=said(
                MESSAGES,
                "design.parallel.of_track",
                **{**item.args, **track, "sentence": item.sentence, "keyed": item.key},
            ),
        )
        for item in issues
    )


def _shift(kind: str, length: float, radius: float) -> float:
    return pi_solver.shift_and_offset(kind, length, radius)[0]


def _length_cap(kind: str, radius: float, deflection: float) -> float:
    """The longest transition of `kind` whose turn does not pass the PI's deflection."""
    if kind == "cubic_parabola":
        return arc_length_from_projected(
            2.0 * radius * math.tan(min(deflection, _CUBIC_TURN_CAP_RAD)), radius
        )
    return 2.0 * radius * deflection


def solve_length(kind: str, radius: float, target: float, guess: float, cap: float) -> float | None:
    """The length L ≥ 0 of a `kind` transition onto radius `radius` whose shift is `target` (≥ 0), within
    SHIFT_TOL_M: bracketed between 0 and `cap`, by secant steps that fall back to bisection. None when even
    `cap` gives too little shift."""
    if target <= 0.0:
        return 0.0
    lo, f_lo = 0.0, -target
    hi = min(max(guess, 1e-6), cap)
    f_hi = _shift(kind, hi, radius) - target
    while f_hi < 0.0:
        if hi >= cap:
            return None
        lo, f_lo = hi, f_hi
        hi = min(2.0 * hi, cap)
        f_hi = _shift(kind, hi, radius) - target
    if f_hi <= SHIFT_TOL_M:
        return hi
    x0, f0, x1, f1 = lo, f_lo, hi, f_hi
    best, best_f = hi, f_hi
    for _ in range(_SOLVE_STEPS):
        x = x1 - f1 * (x1 - x0) / (f1 - f0) if f1 != f0 else 0.5 * (lo + hi)
        if not lo < x < hi:
            x = 0.5 * (lo + hi)
        fx = _shift(kind, x, radius) - target
        if abs(fx) < abs(best_f):
            best, best_f = x, fx
        if abs(fx) <= SHIFT_TOL_M:
            break
        width = hi - lo
        if fx < 0.0:
            lo = x
        else:
            hi = x
        x0, f0, x1, f1 = x1, f1, x, fx
        if hi - lo > 0.5 * width and (x1 - x0) != 0.0:
            mid = 0.5 * (lo + hi)
            f_mid = _shift(kind, mid, radius) - target
            if abs(f_mid) < abs(best_f):
                best, best_f = mid, f_mid
            if f_mid < 0.0:
                lo = mid
            else:
                hi = mid
            x0, f0, x1, f1 = x1, f1, mid, f_mid
        if hi - lo <= 4.0 * math.ulp(hi):
            break
    return best


def _normal(points: np.ndarray, i: int) -> np.ndarray:
    """The left normal of the straight from PI `i` to PI `i + 1`."""
    u = pi_solver.unit(points[i + 1] - points[i])[0]
    return np.array([-u[1], u[0]])


def _offset_at(points: np.ndarray, k: int, d: float, side: int) -> tuple[np.ndarray, str | None]:
    """The offset point of PI `k` and, when its straights fold back on themselves, the sentence that says so
    (the point is then PI `k`'s own). It reads only PIs k − 1 to k + 1."""
    m = len(points)
    if k == 0:
        return points[0] + side * d * _normal(points, 0), None
    if k == m - 1:
        return points[m - 1] + side * d * _normal(points, m - 2), None
    half = _normal(points, k - 1) + _normal(points, k)
    norm = float(np.hypot(half[0], half[1]))
    cos_half = norm / 2.0
    if cos_half <= 1e-12:
        return points[k].copy(), said(MESSAGES, "design.parallel.folds_back", pi=k)
    return points[k] + (side * d / cos_half) * (half / norm), None


def _offset_polygon(points: np.ndarray, d: float, side: int) -> tuple[np.ndarray, list[str | None]]:
    """The derived PIs: the ends moved by s·d along their straight's normal, and each inner PI along its angle
    bisector by d / cos(D/2), the intersection of the two offset straights. A sentence for a PI whose
    straights fold back on themselves."""
    out = np.empty_like(points)
    problems: list[str | None] = [None] * len(points)
    for k in range(len(points)):
        out[k], problems[k] = _offset_at(points, k, d, side)
    return out, problems


def _curve(
    k: int, pi: PI, deflection: tuple[float, float], rule: SpacingRule, side: int
) -> tuple[PI | None, list[Issue]]:
    """The derived curve at PI `k`: its concentric radius and its solved transitions, or the issues."""
    sigma, turn = deflection
    radius = pi.radius
    assert radius is not None
    e = rule.widening_at(radius)
    inside = side == sigma
    width = rule.d + e
    if inside and width >= radius:
        return None, [
            Issue(
                "PI",
                k,
                said(
                    MESSAGES,
                    "design.parallel.reaches_centre",
                    **_amount(rule, e),
                    pi=k,
                    width=width,
                    radius=radius,
                ),
            )
        ]
    new_radius = radius - width if inside else radius + width
    issues: list[Issue] = []
    specs: list[TransitionSpec] = []
    for label, spec in (("entry", pi.entry), ("exit", pi.exit)):
        built = spec.kind != "none" and spec.length > 0.0
        shift = _shift(spec.kind, spec.length, radius) if built else 0.0
        target = shift + e if inside else shift - e
        if target < 0.0:
            issues.append(
                Issue(
                    "PI",
                    k,
                    said(
                        MESSAGES,
                        "design.parallel.larger_than_shift",
                        **_amount(rule, e),
                        pi=k,
                        shift=shift,
                        end=label,
                    ),
                )
            )
            continue
        if spec.kind == "none":
            if target > 0.0:
                issues.append(
                    Issue(
                        "PI",
                        k,
                        said(
                            MESSAGES,
                            "design.parallel.needs_transition",
                            **_amount(rule, e),
                            pi=k,
                            end=label,
                        ),
                    )
                )
                continue
            specs.append(spec)
            continue
        if built and shift > 0.0:
            guess = spec.length * math.sqrt(new_radius * target / (radius * shift))
        else:
            guess = math.sqrt(24.0 * new_radius * target)
        cap = _length_cap(spec.kind, new_radius, turn)
        length = solve_length(spec.kind, new_radius, target, guess, cap)
        if length is None:
            issues.append(
                Issue(
                    "PI",
                    k,
                    said(
                        MESSAGES,
                        "design.parallel.transition_too_long",
                        **_amount(rule, e),
                        pi=k,
                        end=label,
                        turn=math.degrees(turn),
                        radius=new_radius,
                    ),
                )
            )
            continue
        specs.append(TransitionSpec(spec.kind, length))
    if issues:
        return None, issues
    return replace(pi, radius=new_radius, entry=specs[0], exit=specs[1]), []


def _derived_pi(
    reference: AlignmentDesign,
    points: np.ndarray,
    k: int,
    offset: np.ndarray,
    problem: str | None,
    rule: SpacingRule,
    side: int,
) -> tuple[PI, list[Issue]]:
    """The derived PI `k` from its offset point and the reference's PIs: moved to `offset`, and given its
    concentric curve when it has one and its straights do not fold back. Returns the PI and the issues of
    its curve."""
    pi = reference.pis[k]
    moved = replace(pi, e=float(offset[0]), n=float(offset[1]))
    if 0 < k < len(points) - 1 and pi.radius is not None and problem is None:
        u_in, _ = pi_solver.unit(points[k] - points[k - 1])
        u_out, _ = pi_solver.unit(points[k + 1] - points[k])
        curve, found = _curve(k, moved, pi_solver.deflection(u_in, u_out), rule, side)
        return (moved if curve is None else curve), found
    return moved, []


def _derived_pis(
    reference: AlignmentDesign, rule: SpacingRule, side: int
) -> tuple[tuple[PI, ...], list[Issue]]:
    points = np.array([[p.e, p.n] for p in reference.pis], dtype=np.float64)
    offset, problems = _offset_polygon(points, rule.d, side)
    issues = [Issue("PI", k, text) for k, text in enumerate(problems) if text is not None]
    pis: list[PI] = []
    for k in range(len(points)):
        pi, found = _derived_pi(reference, points, k, offset[k], problems[k], rule, side)
        issues.extend(found)
        pis.append(pi)
    return tuple(pis), issues


def _scaled_ramp(ramp, reference_length: float, derived_length: float):
    length, shape = ramp
    if length is None or reference_length <= 0.0:
        return ramp
    return derived_length * (length / reference_length), shape


def _derived_cant(
    reference: AlignmentDesign, pis: tuple[PI, ...], rule: SpacingRule
) -> tuple[CurveCant, ...]:
    """The reference's cant per curve, its explicit ramps scaled with their transitions, then the rule's
    overrides (a curve without cant in the reference takes the override's)."""
    overrides = {item.pi_index: item.cant_mm for item in rule.cant}
    out: list[CurveCant] = []
    seen: set[int] = set()
    for item in reference.cant:
        k = item.pi_index
        seen.add(k)
        if not 0 <= k < len(pis):
            out.append(item)
            continue
        ref_pi, new_pi = reference.pis[k], pis[k]
        ramp_in = _scaled_ramp(item.ramp_in, ref_pi.entry.length, new_pi.entry.length)
        ramp_out = _scaled_ramp(item.ramp_out, ref_pi.exit.length, new_pi.exit.length)
        out.append(replace(item, cant_mm=overrides.get(k, item.cant_mm), ramp_in=ramp_in, ramp_out=ramp_out))
    out.extend(CurveCant(k, mm) for k, mm in sorted(overrides.items()) if k not in seen)
    return tuple(out)


def project_stations(horizontal: HorizontalAlignment, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(s, y) of each point's nearest point on `horizontal`, y left-positive (`lrs.project_xy`, in chunks)."""
    alignment = Alignment.flat(horizontal)
    points = np.atleast_2d(np.asarray(xy, dtype=np.float64))
    stations = np.empty(len(points))
    offsets = np.empty(len(points))
    for lo in range(0, len(points), _PROJECT_CHUNK):
        s, y = project_xy(alignment, points[lo : lo + _PROJECT_CHUNK])
        stations[lo : lo + _PROJECT_CHUNK] = s
        offsets[lo : lo + _PROJECT_CHUNK] = y
    return stations, offsets


def cross_stations(
    source: HorizontalAlignment, target: HorizontalAlignment, stations: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """The station cross-reference of two tracks: for each station of `source` (clipped to it), the station of
    the nearest point on `target` and the signed distance from it, left of `target` positive. With a derived
    track as `source` and its reference as `target` this is `reference_station(s_derived)`; swapped, its
    inverse."""
    s = np.clip(np.asarray(stations, dtype=np.float64), source.stations[0], source.station_end)
    if s.size == 0:
        return np.empty(0), np.empty(0)
    return project_stations(target, source.point(s))


def _mapped_station(
    value: float, ref: HorizontalAlignment, target: HorizontalAlignment, projected: float
) -> float:
    """The reference's start and end map exactly onto the derived track's; any other station is projected."""
    if value == ref.stations[0]:
        return float(target.stations[0])
    if value == ref.station_end:
        return float(target.station_end)
    return float(np.clip(projected, target.stations[0], target.station_end))


def _curve_radius(
    vpis: list[VPI], i: int, begin: float, end: float, reference_radius: float | None
) -> float | None:
    """The radius of the derived vertical curve at VPI i: the longest symmetric curve about its projected
    station within its projected begin and end, over the derived grade change. The reference's radius when
    the grades do not change there (no curve to map)."""
    if reference_radius is None:
        return None
    s, h = vpis[i].station, vpis[i].height
    grade_in = (h - vpis[i - 1].height) / (s - vpis[i - 1].station)
    grade_out = (vpis[i + 1].height - h) / (vpis[i + 1].station - s)
    change = abs(grade_out - grade_in)
    length = 2.0 * min(s - begin, end - s)
    if change == 0.0 or not length > 0.0:
        return reference_radius
    return length / change


def _curved(count: int, halves) -> list[int]:
    """The indices of the inner VPIs whose vertical curve has a length (their ends are projected too)."""
    return [i for i in range(1, count - 1) if len(halves) == count and halves[i] > 0.0]


def _profile_stations(
    vpis: tuple[VPI, ...], breaks: tuple[ChainageBreak, ...], halves, curved: list[int]
) -> list[float]:
    """The stations `_projected_profile` maps: each VPI, each chainage break, then the begin of each curved
    VPI and the end of each."""
    stations = [v.station for v in vpis] + [c.station for c in breaks]
    stations += [vpis[i].station - halves[i] for i in curved]
    stations += [vpis[i].station + halves[i] for i in curved]
    return stations


def _projected_profile(
    reference: AlignmentDesign, ref_alignment: Alignment, target: HorizontalAlignment
) -> tuple[tuple[VPI, ...], tuple[ChainageBreak, ...]]:
    """The derived VPIs and chainage breaks: each at its projected station, each vertical curve between its
    projected begin and end (module docstring)."""
    ref_h = ref_alignment.horizontal
    assert ref_h is not None
    n = len(reference.vpis)
    halves = ref_alignment.vertical.curve_half_lengths()
    curved = _curved(n, halves)
    stations = _profile_stations(reference.vpis, reference.chainage_breaks, halves, curved)
    if not stations:
        return (), ()
    inside = np.clip(np.array(stations), ref_h.stations[0], ref_h.station_end)
    projected, _ = project_stations(target, ref_h.point(inside))
    mapped = [_mapped_station(s, ref_h, target, float(p)) for s, p in zip(stations, projected, strict=True)]
    m = n + len(reference.chainage_breaks)
    vpis = [replace(v, station=mapped[i]) for i, v in enumerate(reference.vpis)]
    for j, i in enumerate(curved):
        begin, end = mapped[m + j], mapped[m + len(curved) + j]
        vpis[i] = replace(vpis[i], radius=_curve_radius(vpis, i, begin, end, reference.vpis[i].radius))
    breaks = tuple(replace(c, station=mapped[n + i]) for i, c in enumerate(reference.chainage_breaks))
    return tuple(vpis), breaks


def _span_profile(
    old: Evaluation,
    old_reference: Evaluation,
    new_reference: Evaluation,
    target: HorizontalAlignment,
    changed: tuple[float, float] | None,
    delta: float,
) -> tuple[tuple[VPI, ...], tuple[ChainageBreak, ...]] | None:
    """`_projected_profile` for a derived track rebuilt from the span its reference edit changed (ADR 0015
    §6).

    A station is projected only where its point moved: where the reference's point at its station differs
    from the old reference's at the old station, or where the derived track's old station of it lies in
    `changed`, the old stations the derived track changed over. Every other station is its old derived
    station, shifted by `delta` beyond the change (the derived geometry there is unchanged). None when the
    reference's profile has a different shape from the old one's, so the caller projects them all."""
    ref_new, ref_old = new_reference.alignment.horizontal, old_reference.alignment.horizontal
    assert ref_new is not None and ref_old is not None
    n, nb = len(new_reference.design.vpis), len(new_reference.design.chainage_breaks)
    if (
        len(old_reference.design.vpis) != n
        or len(old_reference.design.chainage_breaks) != nb
        or len(old.design.vpis) != n
        or len(old.design.chainage_breaks) != nb
    ):
        return None
    halves_new = new_reference.alignment.vertical.curve_half_lengths()
    halves_old = old_reference.alignment.vertical.curve_half_lengths()
    curved = _curved(n, halves_new)
    if _curved(n, halves_old) != curved:
        return None
    new_stations = _profile_stations(
        new_reference.design.vpis, new_reference.design.chainage_breaks, halves_new, curved
    )
    if not new_stations:
        return (), ()
    old_ref_stations = _profile_stations(
        old_reference.design.vpis, old_reference.design.chainage_breaks, halves_old, curved
    )
    old_feet = np.array(
        _profile_stations(
            old.design.vpis, old.design.chainage_breaks, old.alignment.vertical.curve_half_lengths(), curved
        )
    )
    new_clipped = np.clip(np.array(new_stations), ref_new.stations[0], ref_new.station_end)
    old_clipped = np.clip(np.array(old_ref_stations), ref_old.stations[0], ref_old.station_end)
    moved = np.hypot(*(ref_new.point(new_clipped) - ref_old.point(old_clipped)).T) > GEOMETRY_TOL_M
    if changed is None:
        in_changed = np.zeros(len(old_feet), dtype=bool)
        mapped = old_feet
    else:
        a, b = changed
        in_changed = (old_feet >= a) & (old_feet <= b)
        mapped = old_feet + np.where(old_feet > b, delta, 0.0)
    stations = [float(s) for s in mapped]
    to_project = np.flatnonzero(in_changed | moved)
    if to_project.size:
        projected, _ = project_stations(target, ref_new.point(new_clipped[to_project]))
        for j, p in zip(to_project, projected, strict=True):
            stations[j] = _mapped_station(new_stations[j], ref_new, target, float(p))
    m = n + nb
    vpis = [replace(v, station=stations[i]) for i, v in enumerate(new_reference.design.vpis)]
    for j, i in enumerate(curved):
        begin, end = stations[m + j], stations[m + len(curved) + j]
        vpis[i] = replace(
            vpis[i], radius=_curve_radius(vpis, i, begin, end, new_reference.design.vpis[i].radius)
        )
    breaks = tuple(
        replace(c, station=stations[n + i]) for i, c in enumerate(new_reference.design.chainage_breaks)
    )
    return tuple(vpis), breaks


def _extent_refusal(key: str, **args) -> Infeasible:
    """A refusal of an extent, keyed (ADR 0019); the derived track's PI 0 names it."""
    error = keyed(MESSAGES, key, **args)
    return Infeasible([Issue("PI", 0, error.message, key=error.key, args=error.message_args)])


def _has_curve(ev: Evaluation, k: int) -> bool:
    unit = ev.horizontal.units[k]
    return unit.entry + unit.arc + unit.exit > 0


def _span(ev: Evaluation, k: int) -> tuple[float, float]:
    """The reference stations PI `k` occupies: its curve's TS and ST, or its vertex when it has no curve."""
    if _has_curve(ev, k):
        return curve_stations(ev, k)
    station = _vertex_station(ev, k)
    return station, station


def _boundaries(ref: Evaluation) -> list[tuple[float, float, int]]:
    """Where the reference's straights end: each inner curve's TS and ST, and each inner angle point's vertex,
    as (lo, hi, PI index). A collinear inner PI without a curve ends no straight."""
    out: list[tuple[float, float, int]] = []
    for k in range(1, len(ref.design.pis) - 1):
        if _has_curve(ref, k) or ref.horizontal.solves[k].deflection > 0.0:
            lo, hi = _span(ref, k)
            out.append((lo, hi, k))
    return out


def _straights(ref: Evaluation) -> list[tuple[float, float, int]]:
    """The reference's straights as (start, end, index of the PI the straight leaves)."""
    out: list[tuple[float, float, int]] = []
    start, lead = ref.alignment.station_start, 0
    for lo, hi, k in _boundaries(ref):
        out.append((start, lo, lead))
        start, lead = hi, k
    out.append((start, ref.alignment.station_end, lead))
    return out


def _nearest_straight(straights: list[tuple[float, float, int]], station: float) -> tuple[float, float, int]:
    def gap(item: tuple[float, float, int]) -> float:
        a, b, _ = item
        return 0.0 if a <= station <= b else min(abs(station - a), abs(station - b))

    return min(straights, key=gap)


def _tangent_refusal(ref: Evaluation, station: float) -> tuple[str, float, float] | None:
    """Why `station` is not on a straight of the reference at least TANGENT_MARGIN_M from its tangent points:
    the reason and the nearest straight's range. None when it is on one."""
    for lo, hi, _ in _boundaries(ref):
        if lo - TANGENT_MARGIN_M < station < hi + TANGENT_MARGIN_M:
            reason = (
                "in a transition or an arc" if lo < station < hi else "within 1 m of a tangent or angle point"
            )
            a, b, _ = _nearest_straight(_straights(ref), station)
            return reason, a, b
    return None


def _derived_refusal(whole: Evaluation, station: float) -> str | None:
    """Why a reference station that is on a straight still cannot end a partial track: it lies in a vertical
    curve or a cant ramp of the full derived track. None when it does not."""
    halves = whole.alignment.vertical.curve_half_lengths()
    for i, vpi in enumerate(whole.design.vpis):
        if halves[i] > 0.0 and abs(station - vpi.station) <= halves[i]:
            return "in a vertical curve of the track"
    for window in whole.cant_windows:
        if window[2] <= station <= window[5]:
            return "in a cant ramp of the track"
    return None


def _cut_track(
    whole: Evaluation, ref: Evaluation, rule: SpacingRule, side: int, extent: ParallelExtent
) -> Evaluation | Infeasible:
    """The partial track: the full derived track `whole` cut at the extent's two ends (T-244, contract 2).
    Each end is the reference point at its station moved by side·d along its straight's normal, and the
    derived PIs of the reference PIs inside the extent are kept with their curves. Its stations start at the
    extent's first station; each vertical and each chainage break inside the extent keeps its place along the
    track."""
    r0, r1 = extent.station_from, extent.station_to
    if not (r0 < r1 and r1 - r0 >= EXTENT_MIN_M):
        return _extent_refusal("design.parallel.extent_order", station_from=r0, station_to=r1)
    start, stop = ref.alignment.station_start, ref.alignment.station_end
    for which, station in (("first", r0), ("last", r1)):
        if not start <= station <= stop:
            return _extent_refusal(
                "design.parallel.extent_outside", which=which, station=station, start=start, stop=stop
            )
    points = np.array([[p.e, p.n] for p in ref.design.pis], dtype=np.float64)
    ref_h = ref.alignment.horizontal
    whole_h = whole.alignment.horizontal
    assert ref_h is not None and whole_h is not None
    ends: list[tuple[np.ndarray, float]] = []
    for which, station in (("first", r0), ("last", r1)):
        refused = _tangent_refusal(ref, station)
        if refused is not None:
            reason, a, b = refused
            return _extent_refusal(
                "design.parallel.extent_not_on_straight",
                which=which,
                station=station,
                reason=reason,
                start=a,
                stop=b,
            )
        a, b, lead = _nearest_straight(_straights(ref), station)
        on_reference = np.asarray(ref_h.point(np.array([station])), dtype=np.float64).reshape(-1, 2)[0]
        point = on_reference + side * rule.d * _normal(points, lead)
        derived_station = float(project_stations(whole_h, point[None, :])[0][0])
        blocked = _derived_refusal(whole, derived_station)
        if blocked is not None:
            return _extent_refusal(
                "design.parallel.extent_not_on_straight",
                which=which,
                station=station,
                reason=blocked,
                start=a,
                stop=b,
            )
        ends.append((point, derived_station))
    (p0, s0), (p1, s1) = ends
    spans = {k: _span(ref, k) for k in range(1, len(ref.design.pis) - 1)}
    keep = [k for k, (lo, hi) in spans.items() if r0 < lo and hi < r1]
    index = {k: j + 1 for j, k in enumerate(keep)}
    pis = (
        PI(float(p0[0]), float(p0[1]), None),
        *(whole.design.pis[k] for k in keep),
        PI(float(p1[0]), float(p1[1]), None),
    )

    def at(station: float) -> float:
        return r0 + (station - s0)

    cant = tuple(replace(c, pi_index=index[c.pi_index]) for c in whole.design.cant if c.pi_index in index)
    base = replace(whole.design, station_start=r0, pis=pis, vpis=(), cant=cant, chainage_breaks=())
    horizontal = _build_horizontal(base)
    if horizontal.issues or horizontal.horizontal is None:
        return Infeasible(horizontal.issues)
    heights = whole.alignment.vertical
    h0 = float(np.atleast_1d(heights.elevation(s0))[0])
    h1 = float(np.atleast_1d(heights.elevation(s1))[0])
    inner = [v for v in whole.design.vpis if s0 < v.station < s1]
    vpis = (
        VPI(r0, h0),
        *(replace(v, station=at(v.station)) for v in inner),
        VPI(horizontal.horizontal.station_end, h1),
    )
    breaks = tuple(
        replace(c, station=at(c.station)) for c in whole.design.chainage_breaks if s0 < c.station < s1
    )
    design = replace(base, vpis=vpis, chainage_breaks=breaks)
    try:
        return _finish(design, horizontal)
    except Infeasible as exc:
        return exc


def derive_parallel_full(
    reference: AlignmentDesign,
    rule: SpacingRule,
    side: int,
    *,
    reference_evaluation: Evaluation | None = None,
    design_id: str | None = None,
    name: str | None = None,
    extent: ParallelExtent | None = None,
) -> Evaluation | Infeasible:
    """The derived track's evaluation, or `Infeasible` with each reason named at its PI (see
    `derive_parallel`). `design_id` and `name` name the derived design; they default to the reference's. With
    an `extent` (T-244) it is the partial track over that reference range, or `Infeasible` with its keyed
    refusal."""
    check_side(side)
    if rule.overrides:
        return Infeasible([Issue("PI", 0, OVERRIDES_SENTENCE)])
    try:
        ref_eval = reference_evaluation if reference_evaluation is not None else evaluate_full(reference)
    except Infeasible as exc:
        return exc
    whole = _whole_track(reference, rule, side, ref_eval, design_id, name)
    if extent is None or isinstance(whole, Infeasible):
        return whole
    return _cut_track(whole, ref_eval, rule, side, extent)


def _whole_track(
    reference: AlignmentDesign,
    rule: SpacingRule,
    side: int,
    ref_eval: Evaluation,
    design_id: str | None,
    name: str | None,
) -> Evaluation | Infeasible:
    """The whole derived track of `reference` (T-178), before any extent cuts it."""
    pis, issues = _derived_pis(reference, rule, side)
    if issues:
        return Infeasible(_prefixed(issues, rule, side))
    trial = replace(
        reference,
        id=reference.id if design_id is None else design_id,
        name=reference.name if name is None else name,
        pis=pis,
        cant=_derived_cant(reference, pis, rule),
    )
    horizontal = _build_horizontal(trial)
    if horizontal.issues or horizontal.horizontal is None:
        return Infeasible(_prefixed(horizontal.issues, rule, side))
    vpis, breaks = _projected_profile(reference, ref_eval.alignment, horizontal.horizontal)
    design = replace(trial, vpis=vpis, chainage_breaks=breaks)
    try:
        return _finish(design, horizontal)
    except Infeasible as exc:
        return Infeasible(_prefixed(exc.items, rule, side))


def derive_parallel(reference: AlignmentDesign, rule: SpacingRule, side: int) -> AlignmentDesign | Infeasible:
    """The track derived from `reference` on `side` (+1 left, −1 right) by `rule`, as a design of its own with
    the reference's id and name (the caller gives it its own), or `Infeasible` naming each PI that cannot be
    built. Raises `ValueError` for a side that is not ±1."""
    result = derive_parallel_full(reference, rule, side)
    return result if isinstance(result, Infeasible) else result.design


def _common_ends(old: tuple[PI, ...], new: tuple[PI, ...]) -> tuple[int, int]:
    """The lengths of the PI lists' common prefix and common suffix (the suffix never overlaps the prefix)."""
    common = min(len(old), len(new))
    p = 0
    while p < common and old[p] == new[p]:
        p += 1
    q = 0
    while q < common - p and old[-1 - q] == new[-1 - q]:
        q += 1
    return p, q


def _dirty_range(p: int, q: int, m_old: int, m_new: int) -> range:
    """The new PI indices whose derived PI may differ: those whose offset reads a reference PI that changed
    (PI k reads k − 1 to k + 1), that is from the first changed PI's neighbour to the last changed PI's
    neighbour."""
    if m_old == m_new and p == m_new:
        return range(0)
    return range(max(p - 1, 0), min(m_new - q, m_new - 1) + 1)


def derive_span_local(
    old: Evaluation,
    old_reference: Evaluation,
    new_reference: Evaluation,
    rule: SpacingRule,
    side: int,
    *,
    design_id: str | None = None,
    name: str | None = None,
    extent: ParallelExtent | None = None,
) -> Evaluation | Infeasible:
    """`derive_parallel_full` of `new_reference` with the derived track `old` (derived from `old_reference`)
    as the starting point: only the derived PIs the reference edit could move are derived again, the
    horizontal is built from the units `old` had, and the profile is projected only where it moved
    (`_span_profile`). The result is the same derived track within rounding (ADR 0015 §6, T-205). Its own
    changed span is the one `regenerate` reads. A partial track (`extent`, T-244) is derived in full: its PIs
    are not those of the reference one for one."""
    check_side(side)
    if rule.overrides:
        return Infeasible([Issue("PI", 0, OVERRIDES_SENTENCE)])
    if extent is not None:
        return derive_parallel_full(
            new_reference.design,
            rule,
            side,
            reference_evaluation=new_reference,
            design_id=design_id,
            name=name,
            extent=extent,
        )
    reference = new_reference.design
    old_pis, new_pis = old_reference.design.pis, reference.pis
    m_old, m_new = len(old_pis), len(new_pis)
    p, q = _common_ends(old_pis, new_pis)
    dirty = _dirty_range(p, q, m_old, m_new)
    lo, hi = (dirty[0], dirty[-1]) if len(dirty) else (m_new, m_new - 1)
    shift = m_old - m_new
    points = np.array([[pi.e, pi.n] for pi in new_pis], dtype=np.float64)
    pis: list[PI] = []
    issues: list[Issue] = []
    for k in range(m_new):
        if lo <= k <= hi:
            offset, problem = _offset_at(points, k, rule.d, side)
            pi, found = _derived_pi(reference, points, k, offset, problem, rule, side)
            issues.extend(found)
            pis.append(pi)
        else:
            pis.append(old.design.pis[k if k < lo else k + shift])
    if issues:
        return Infeasible(_prefixed(issues, rule, side))
    trial = replace(
        reference,
        id=reference.id if design_id is None else design_id,
        name=reference.name if name is None else name,
        pis=tuple(pis),
        cant=_derived_cant(reference, tuple(pis), rule),
    )
    same_count = m_old == m_new
    horizontal = _build_horizontal(
        trial, old.horizontal if same_count else None, list(dirty) if same_count else None
    )
    if horizontal.issues or horizontal.horizontal is None:
        return Infeasible(_prefixed(horizontal.issues, rule, side))
    windows, _ = _cant_windows(trial, horizontal)
    changed = _changed_stations(
        old.horizontal,
        horizontal,
        old.design.cant,
        trial.cant,
        old.cant_windows,
        tuple(windows),
        old.alignment.station_start,
    )
    delta = float(horizontal.horizontal.length - old.horizontal.horizontal.length) if changed else 0.0
    profile = _span_profile(old, old_reference, new_reference, horizontal.horizontal, changed, delta)
    if profile is None:
        profile = _projected_profile(reference, new_reference.alignment, horizontal.horizontal)
    vpis, breaks = profile
    try:
        return _finish(replace(trial, vpis=vpis, chainage_breaks=breaks), horizontal)
    except Infeasible as exc:
        return Infeasible(_prefixed(exc.items, rule, side))


# --- regeneration ------------------------------------------------------------------------------------------


def _same_element(x, y) -> bool:
    """Whether two horizontal elements are the same within GEOMETRY_TOL_M, HEADING_TOL_RAD and
    CURVATURE_TOL. A derived PI that moves along an unchanged offset straight recomputes that straight's
    heading, which changes it by rounding alone; that must not widen the span."""
    if x.kind != y.kind or abs(x.length - y.length) > GEOMETRY_TOL_M:
        return False
    for p, q in ((x.start, y.start), (x.end, y.end)):
        if float(np.hypot(*(np.asarray(p) - np.asarray(q)))) > GEOMETRY_TOL_M:
            return False
    for a, b in ((x.heading_start, y.heading_start), (x.heading_end, y.heading_end)):
        if abs(math.remainder(a - b, 2.0 * math.pi)) > HEADING_TOL_RAD:
            return False
    return (
        abs(x.curvature_start - y.curvature_start) <= CURVATURE_TOL
        and abs(x.curvature_end - y.curvature_end) <= CURVATURE_TOL
    )


def _same_unit(x: _Unit, y: _Unit) -> bool:
    return len(x.segments) == len(y.segments) and all(
        _same_element(a, b) for a, b in zip(x.segments, y.segments, strict=True)
    )


def _shared_or_same_unit(x: _Unit, y: _Unit) -> bool:
    """Whether two units are one object (an incremental build keeps the units it did not rebuild) or the same
    within the tolerances of `_same_unit`."""
    return x is y or _same_unit(x, y)


def _changed_units(old_h: _Horizontal, new_h: _Horizontal) -> tuple[range, range]:
    """`alignment_design._changed_ranges` with `_same_unit` for equality: the unit indices that differ, from
    the first to the last, in the old and new derived tracks."""
    mo, mn = len(old_h.units), len(new_h.units)
    common = min(mo, mn)
    p = 1
    while p < common and _shared_or_same_unit(old_h.units[p], new_h.units[p]):
        p += 1
    q = 0
    while q < common - p and _shared_or_same_unit(old_h.units[mo - 1 - q], new_h.units[mn - 1 - q]):
        q += 1
    return range(p, mo - q), range(p, mn - q)


def _first_straight_turned(old_h: _Horizontal, new_h: _Horizontal) -> bool:
    """Whether the first straight's start or heading changed beyond the tolerance (ADR 0015 §6)."""
    old_first, new_first = _first_straight(old_h), _first_straight(new_h)
    if old_first is None or new_first is None:
        return old_first is not new_first
    moved = float(np.hypot(old_first.start_x - new_first.start_x, old_first.start_y - new_first.start_y))
    turned = abs(math.remainder(old_first.heading_start - new_first.heading_start, 2.0 * math.pi))
    return moved > GEOMETRY_TOL_M or turned > HEADING_TOL_RAD


def _horizontal_range(old: Evaluation, new: Evaluation) -> tuple[float, float] | None:
    """The old stations [a, b] over which the derived track's plan or cant changed, as `apply_horizontal`
    finds them but with `_same_unit` for equality; None when neither changed."""
    return _changed_stations(
        old.horizontal,
        new.horizontal,
        old.design.cant,
        new.design.cant,
        old.cant_windows,
        new.cant_windows,
        old.alignment.station_start,
    )


def _changed_stations(
    old_h: _Horizontal,
    new_h: _Horizontal,
    old_cant: tuple[CurveCant, ...],
    new_cant: tuple[CurveCant, ...],
    old_windows: tuple,
    new_windows: tuple,
    old_start: float,
) -> tuple[float, float] | None:
    """`_horizontal_range` from the parts of the two evaluations it reads: the old stations [a, b] over which
    the plan, the cant or a ramp shape changed; None when none did."""
    assert old_h.horizontal is not None
    range_old, range_new = _changed_units(old_h, new_h)
    old_points = [_unit_range(old_h, k) for k in range_old]
    new_points = [_unit_range(new_h, k) for k in range_new]
    old_cant_by = {c.pi_index: c for c in old_cant}
    new_cant_by = {c.pi_index: c for c in new_cant}
    cant_pis = {k for k in set(old_cant_by) | set(new_cant_by) if old_cant_by.get(k) != new_cant_by.get(k)}
    old_shapes = _ramp_shapes(old_h, old_cant)
    new_shapes = _ramp_shapes(new_h, new_cant)
    shape_pis = {k for k in set(old_shapes) | set(new_shapes) if old_shapes.get(k) != new_shapes.get(k)}
    window_pis = cant_pis | set(range_old) | set(range_new) | shape_pis
    old_points += [(w[2], w[5]) for w in old_windows if w[0] in window_pis]
    new_points += [(w[2], w[5]) for w in new_windows if w[0] in window_pis]
    if not old_points and not new_points:
        return None
    if not old_points:
        p = min(range_old.start, len(old_h.offsets) - 1)
        s = float(old_h.horizontal.stations[old_h.offsets[p]])
        old_points = [(s, s)]
    a = min(x for x, _ in old_points)
    b = max(y for _, y in old_points)
    if _first_straight_turned(old_h, new_h):
        a = min(a, old_start)
    return a, b


def _mapped(s: float, a_b: tuple[float, float] | None, delta: float) -> float | None:
    """Where an old station of the derived track lies after the edit when the track did not change there:
    itself before the changed range, shifted by Δ beyond it; None inside it."""
    if a_b is None or s <= a_b[0]:
        return s
    if s > a_b[1]:
        return s + delta
    return None


def _kept_or_projected(old: tuple, projected: tuple, a_b: tuple[float, float] | None, delta: float) -> tuple:
    """The derived VPIs (or chainage breaks) after a reference edit. Each takes its newly projected station
    and radius, but keeps its old station (shifted by Δ beyond the changed range) when that is the same place
    within STATION_TOL_M, and then its old radius when that is the same within RADIUS_REL_TOL; so the profile
    where the track did not change is exactly the one of before."""
    if len(old) != len(projected):
        return projected
    out: list = []
    for was, now in zip(old, projected, strict=True):
        mapped = _mapped(was.station, a_b, delta)
        if mapped is None or abs(mapped - now.station) > STATION_TOL_M:
            out.append(now)
            continue
        kept = replace(now, station=mapped)
        if isinstance(was, VPI) and _same_radius(was.radius, now.radius):
            kept = replace(kept, radius=was.radius)
        out.append(kept)
    return tuple(out)


def _same_radius(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= RADIUS_REL_TOL * max(abs(a), abs(b))


def _vertical_region(
    old: Evaluation, final: Evaluation, changed: list[int], a_b: tuple[float, float] | None, delta: float
) -> tuple[float, float]:
    """The old stations a set of changed VPIs reaches: from the previous VPI's curve start to the next VPI's
    curve end, on the larger of the old and new half-lengths, with the end rule (ADR 0015 §6). A new station
    is taken back to an old one through the changed range."""
    st_old = [v.station for v in old.design.vpis]
    st_new = [v.station for v in final.design.vpis]
    halves_old = old.alignment.vertical.curve_half_lengths()
    halves_new = final.alignment.vertical.curve_half_lengths()

    def back(s: float, low: bool) -> float:
        if a_b is None or s <= a_b[0]:
            return s
        if s > a_b[1] + delta:
            return s - delta
        return a_b[0] if low else a_b[1]

    n = len(st_new)
    lo, hi = math.inf, -math.inf
    for i in changed:
        left = i - 1 if i > 0 else i
        right = i + 1 if i < n - 1 else i
        half_left = max(halves_new[left], halves_old[left])
        half_right = max(halves_new[right], halves_old[right])
        lo = min(lo, st_old[left] - half_left, back(st_new[left] - half_left, True), st_old[i])
        hi = max(hi, st_old[right] + half_right, back(st_new[right] + half_right, False), st_old[i])
    first = (st_old[0], st_new[0]) if min(changed) <= 1 else None
    last = (st_old[-1], st_new[-1]) if max(changed) >= n - 2 else None
    return _extend_to_ends(lo, hi, first, last, old.alignment.station_start, old.alignment.station_end)


def regenerate(
    old: Evaluation,
    new_reference: Evaluation,
    rule: SpacingRule,
    side: int,
    *,
    old_reference: Evaluation | None = None,
    extent: ParallelExtent | None = None,
) -> EditResult | None | Infeasible:
    """The derived track `old` rebuilt after its reference changed to `new_reference`: the new design (with
    `old`'s id and name), its own changed span and Δ (ADR 0015 §6), and its evaluation. Outside that span
    the derived track keeps its plan within GEOMETRY_TOL_M and its VPIs and chainage breaks their exact
    stations, shifted by Δ beyond it. None when the derived track does not change; `Infeasible` with the
    derived track's sentences when it cannot be built. With `old_reference` (the reference before the
    edit) the track is derived span-locally (`derive_span_local`); without it, from the whole reference. A
    partial track (`extent`) is derived again in full, over its whole length (T-244)."""
    if extent is not None:
        full = derive_parallel_full(
            new_reference.design,
            rule,
            side,
            reference_evaluation=new_reference,
            design_id=old.design.id,
            name=old.design.name,
            extent=extent,
        )
        if isinstance(full, Infeasible):
            return full
        if full.design == old.design:
            return None
        start, end = old.alignment.station_start, old.alignment.station_end
        delta = float(full.alignment.horizontal.length - old.alignment.horizontal.length)
        return EditResult(
            full.design, EditSpan(old.design.id, (start, end), (start, end + delta), delta), full
        )
    if old_reference is None:
        full = derive_parallel_full(
            new_reference.design,
            rule,
            side,
            reference_evaluation=new_reference,
            design_id=old.design.id,
            name=old.design.name,
        )
    else:
        full = derive_span_local(
            old, old_reference, new_reference, rule, side, design_id=old.design.id, name=old.design.name
        )
    if isinstance(full, Infeasible):
        return full
    if full.design == old.design:
        return None
    a_b = _horizontal_range(old, full)
    assert old.horizontal.horizontal is not None and full.horizontal.horizontal is not None
    delta = float(full.horizontal.horizontal.length - old.horizontal.horizontal.length) if a_b else 0.0
    vpis = _kept_or_projected(old.design.vpis, full.design.vpis, a_b, delta)
    breaks = _kept_or_projected(old.design.chainage_breaks, full.design.chainage_breaks, a_b, delta)
    final_design = replace(full.design, vpis=vpis, chainage_breaks=breaks)
    if final_design == old.design:
        return None
    try:
        final = _finish(final_design, full.horizontal) if final_design != full.design else full
    except Infeasible as exc:
        return Infeasible(_prefixed(exc.items, rule, side))
    start, end = old.alignment.station_start, old.alignment.station_end
    old_stations = [v.station for v in old.design.vpis]
    lo, hi = math.inf, -math.inf
    if a_b is not None:
        lo, hi = a_b
        if delta != 0.0 or any(a_b[0] < s <= a_b[1] for s in old_stations):
            lo, hi = _profile_extent(
                old_stations,
                old.alignment.vertical.curve_half_lengths(),
                final.alignment.vertical.curve_half_lengths(),
                a_b[0],
                a_b[1],
                start,
                end,
            )
    if len(old.design.vpis) != len(vpis):
        lo, hi = start, end
    else:
        changed: list[int] = []
        halves_old = old.alignment.vertical.curve_half_lengths()
        halves_new = final.alignment.vertical.curve_half_lengths()
        for i, (was, now) in enumerate(zip(old.design.vpis, vpis, strict=True)):
            mapped = _mapped(was.station, a_b, delta)
            if mapped is None or replace(was, station=mapped) == now:
                continue
            if replace(was, station=mapped, radius=now.radius) == now:
                # A new radius alone changes only this VPI's own curve.
                half = max(halves_old[i], halves_new[i])
                lo, hi = min(lo, was.station - half), max(hi, was.station + half)
            else:
                changed.append(i)
        if changed:
            region = _vertical_region(old, final, changed, a_b, delta)
            lo, hi = min(lo, region[0]), max(hi, region[1])
    if not math.isfinite(lo):
        return EditResult(final_design, EditSpan(old.design.id, (start, start), (start, start), 0.0), final)
    lo, hi = max(lo, start), min(hi, end)
    return EditResult(final_design, EditSpan(old.design.id, (lo, hi), (lo, hi + delta), delta), final)


def respace(
    old: Evaluation,
    reference: Evaluation,
    rule: SpacingRule,
    side: int,
    *,
    extent: ParallelExtent | None = None,
) -> EditResult | None | Infeasible:
    """The derived track `old` with a new spacing rule, side or extent: rebuilt from `reference`, with the
    whole track as its span. None when nothing changes; `Infeasible` with its sentences when it cannot be
    built."""
    full = derive_parallel_full(
        reference.design,
        rule,
        side,
        reference_evaluation=reference,
        design_id=old.design.id,
        name=old.design.name,
        extent=extent,
    )
    if isinstance(full, Infeasible):
        return full
    if full.design == old.design:
        return None
    start, end = old.alignment.station_start, old.alignment.station_end
    delta = float(full.alignment.horizontal.length - old.alignment.horizontal.length)
    return EditResult(full.design, EditSpan(old.design.id, (start, end), (start, end + delta), delta), full)

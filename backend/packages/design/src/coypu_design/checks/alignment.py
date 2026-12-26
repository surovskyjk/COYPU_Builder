"""The alignment-and-speed checks (ADR 0021 §2, D31's first family). Each runs on one design.

The band a limit comes from is chosen by the speed where it applies. That is the design's line speed when it
has one. Otherwise:
- on a curve (its arc, its transitions and its cant ramps), the permitted speed on the arc
  (`speed.curve_speed`);
- on a station range inside one arc, the same;
- on any other range (a straight, a grade, a vertical curve on a straight), the highest band's top speed, the
  speed a straight permits.

Each issue names its PI or VPI in `args`, the design whose stations it is on (`design`), and its station
range. The element-length checks leave out a junction's generated legs, whose geometry is the family's, and
report each in `not_checked` with the reason `junction_geometry` (T-252); every other check of a leg runs. A
violation is a value beyond its limit by more than `TOLERANCE`, so a value computed from the limit itself (the
cant deficiency at the permitted speed) is not one.

`alignment.heading_kink` (T-256) reads the imported alignments, not the designs: one issue per heading kink
between two imported elements, a warning at the kink's station, with its angle against the project's kink
threshold. It needs no limit of a pack.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import VPI, Evaluation, _ramp_shapes
from coypu_design.alignment.derive import DEFAULT_KINK_DEG, heading_kinks
from coypu_design.alignment.parallel_profile import JOINT_REACH_M
from coypu_design.checks import speed as speeds
from coypu_design.checks.issues import JUNCTION_GEOMETRY, Issue
from coypu_design.checks.registry import (
    IMPORT_SUBJECT,
    Check,
    Context,
    register,
    view_imports,
    view_kink_deg,
    view_leg,
)
from coypu_design.rules.pack import VELOCITY

FAMILY: Final = "alignment"
TOLERANCE: Final = 1e-9
_TOUCH_M: Final = 1e-3
"""Vertical curves whose ends are this near to each other touch."""
MS_TO_KMH: Final = 3.6
MIN_SPEED: Final = "x_min_speed_kmh"
_READS: Final = frozenset({"alignment_design"})
KINK: Final = "alignment.heading_kink"
_IMPORT_READS: Final = frozenset({"alignment"})


@dataclass(frozen=True)
class Curve:
    """A circular curve of a design: its PI, radius, key stations and cant. `ramp_in` and `ramp_out` are
    (start, end, shape) of the cant ramps, or None without cant."""

    pi: int
    radius: float
    ts: float
    sc: float
    cs: float
    st: float
    cant_mm: float
    ramp_in: tuple[float, float, str] | None
    ramp_out: tuple[float, float, str] | None


def curves(ev: Evaluation) -> list[Curve]:
    """The circular curves of an evaluated design, by PI."""
    h = ev.horizontal
    hz = h.horizontal
    assert hz is not None
    stations = hz.stations
    windows = {window[0]: window for window in ev.cant_windows}
    shapes = _ramp_shapes(h, ev.design.cant)
    found: list[Curve] = []
    for k, solve in enumerate(h.solves):
        if solve.radius is None or not 0 < k < len(h.solves) - 1:
            continue
        unit = h.units[k]
        if unit.entry + unit.arc + unit.exit == 0:
            continue
        first = h.offsets[k] + unit.pre_count
        sc_index = first + unit.entry
        cs_index = sc_index + unit.arc
        st_index = cs_index + unit.exit
        window = windows.get(k)
        cant = 0.0 if window is None else float(window[1])
        ramp_in = ramp_out = None
        if window is not None:
            shape_in, shape_out = shapes.get(k, ("linear", "linear"))
            ramp_in = (float(window[2]), float(window[3]), shape_in)
            ramp_out = (float(window[4]), float(window[5]), shape_out)
        found.append(
            Curve(
                pi=k,
                radius=float(solve.radius),
                ts=float(stations[first]),
                sc=float(stations[sc_index]),
                cs=float(stations[cs_index]),
                st=float(stations[st_index]),
                cant_mm=cant,
                ramp_in=ramp_in,
                ramp_out=ramp_out,
            )
        )
    return found


class _Design:
    """One design as the checks of this family read it, with its curves and speeds worked out once."""

    def __init__(self, ctx: Context, design_id: str) -> None:
        ev = ctx.view.evaluation(design_id)
        assert ev is not None
        self.ctx = ctx
        self.id = design_id
        self.ev = ev
        self.mode = ctx.view.mode(design_id)
        self.pack = ctx.pack(self.mode)
        self.base = ev.design.base_mm
        self.line_speed = ctx.view.line_speed_kmh(design_id)
        self.curves = curves(ev)

    def curve_speed(self, curve: Curve) -> float | None:
        if self.line_speed is not None:
            return self.line_speed
        assert self.pack is not None
        return speeds.curve_speed(self.pack, self.mode, curve.radius, curve.cant_mm, self.base)

    def range_speed(self, a: float, b: float) -> float | None:
        """The speed that chooses the band on [a, b]: the line speed, the arc's speed inside one arc, else
        the speed of a straight."""
        if self.line_speed is not None:
            return self.line_speed
        for curve in self.curves:
            if curve.sc - TOLERANCE <= a and b <= curve.cs + TOLERANCE:
                return self.curve_speed(curve)
        assert self.pack is not None
        return speeds.curve_speed(self.pack, self.mode, None, 0.0, self.base)

    def limit(self, check: str, name: str, speed: float | None) -> float | None:
        return self.ctx.limit(check, name, self.mode, speed)

    def rule(self, name: str, speed: float | None) -> str:
        return self.ctx.rule(name, self.mode, speed)

    def measured(
        self, check: str, speed: float | None, value: float, limit: float, unit: str, a: float, b: float
    ) -> None:
        """Say what a check measured on [a, b] (T-293); the check and its limit share their name."""
        if self.ctx.record is not None:
            rule, least = self.rule(check, speed), ".min" in check
            place = {"design": self.id, "s_from": a, "s_to": b}
            self.ctx.measured(check, rule, value, limit, least=least, unit=unit, **place)

    def issue(
        self,
        check: str,
        *,
        s_from: float,
        s_to: float,
        value: float | None,
        limit: float,
        unit: str,
        rule: str = "",
        **args: object,
    ) -> Issue:
        return Issue.make(
            check,
            FAMILY,
            objects=(self.id,),
            s_from=s_from,
            s_to=s_to,
            value=value,
            limit=limit,
            unit=unit,
            args={"design": self.id, **args},
            rule=rule,
        )


def _cached(ctx: Context, design_id: str) -> _Design:
    key = ("alignment", design_id)
    found = ctx.cache.get(key)
    if not isinstance(found, _Design):
        found = _Design(ctx, design_id)
        ctx.cache[key] = found
    return found


def _speed_arg(value: float | None) -> float | None:
    return None if value is None or math.isinf(value) else value


# --- the checks --------------------------------------------------------------------------------------------


def _radius(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    for curve in d.curves:
        speed = d.curve_speed(curve)
        limit = d.limit("radius.min", "radius.min", speed)
        if limit is not None:
            d.measured("radius.min", speed, curve.radius, limit, "m", curve.sc, curve.cs)
        if limit is not None and curve.radius < limit - TOLERANCE:
            yield d.issue(
                "radius.min",
                rule=d.rule("radius.min", speed),
                s_from=curve.sc,
                s_to=curve.cs,
                value=curve.radius,
                limit=limit,
                unit="m",
                pi=curve.pi,
                speed_kmh=_speed_arg(speed),
            )


def _cant(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    for curve in d.curves:
        if curve.ramp_in is None:
            continue
        speed = d.curve_speed(curve)
        limit = d.limit("cant.max", "cant.max", speed)
        if limit is not None:
            d.measured("cant.max", speed, curve.cant_mm, limit, "mm", curve.sc, curve.cs)
        if limit is not None and curve.cant_mm > limit + TOLERANCE:
            yield d.issue(
                "cant.max",
                rule=d.rule("cant.max", speed),
                s_from=curve.sc,
                s_to=curve.cs,
                value=curve.cant_mm,
                limit=limit,
                unit="mm",
                pi=curve.pi,
                speed_kmh=_speed_arg(speed),
            )


def _deficiency(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    for curve in d.curves:
        speed = d.curve_speed(curve)
        if speed is None:
            ctx.not_checked("cant_deficiency.max", "cant_deficiency.max")
            continue
        limit = d.limit("cant_deficiency.max", "cant_deficiency.max", speed)
        if limit is None:
            continue
        value = speeds.deficiency(speed, curve.radius, curve.cant_mm, d.base)
        d.measured("cant_deficiency.max", speed, value, limit, "mm", curve.sc, curve.cs)
        if value > limit + TOLERANCE:
            yield d.issue(
                "cant_deficiency.max",
                rule=d.rule("cant_deficiency.max", speed),
                s_from=curve.sc,
                s_to=curve.cs,
                value=value,
                limit=limit,
                unit="mm",
                pi=curve.pi,
                speed_kmh=_speed_arg(speed),
            )


def _min_speed(d: _Design, speed: float | None) -> float | None:
    assert d.pack is not None
    found = d.pack.extension(MIN_SPEED, d.mode, speed)
    if found is None or found.dimension != VELOCITY:
        return None
    return found.value * MS_TO_KMH


def _excess(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    for curve in d.curves:
        speed = d.curve_speed(curve)
        slowest = _min_speed(d, speed)
        if slowest is None:
            ctx.not_checked("cant_excess.max", MIN_SPEED)
            continue
        limit = d.limit("cant_excess.max", "cant_excess.max", speed)
        if limit is None:
            continue
        value = speeds.excess(slowest, curve.radius, curve.cant_mm, d.base)
        d.measured("cant_excess.max", speed, value, limit, "mm", curve.sc, curve.cs)
        if value > limit + TOLERANCE:
            yield d.issue(
                "cant_excess.max",
                rule=d.rule("cant_excess.max", speed),
                s_from=curve.sc,
                s_to=curve.cs,
                value=value,
                limit=limit,
                unit="mm",
                pi=curve.pi,
                speed_kmh=slowest,
            )


BLOSS_PEAK: Final = 1.5
"""The steepest gradient of a Bloss ramp, as a multiple of a linear ramp's: d/dt(3t² − 2t³) peaks at 1.5."""


def _ramp(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    for curve in d.curves:
        if curve.ramp_in is None or curve.ramp_out is None or curve.cant_mm <= 0.0:
            continue
        speed = d.curve_speed(curve)
        limit = d.limit("cant_ramp.max_gradient", "cant_ramp.max_gradient", speed)
        if limit is None:
            continue
        for side, (start, end, shape) in (("in", curve.ramp_in), ("out", curve.ramp_out)):
            length = end - start
            peak = BLOSS_PEAK if shape == "bloss" else 1.0
            value = None if length <= TOLERANCE else peak * curve.cant_mm / length
            if value is not None:
                d.measured("cant_ramp.max_gradient", speed, value, limit, "‰", start, end)
            if value is None or value > limit + TOLERANCE:
                yield d.issue(
                    "cant_ramp.max_gradient",
                    rule=d.rule("cant_ramp.max_gradient", speed),
                    s_from=start,
                    s_to=end,
                    value=value,
                    limit=limit,
                    unit="‰",
                    pi=curve.pi,
                    ramp=side,
                    shape=shape,
                )


def _grade_lines(vpis: Sequence[VPI]) -> list[tuple[int, int]]:
    """The grade lines of a profile as pairs of VPI indices. A point the derivation of a parallel track added
    (`VPI.derived`, T-309) does not end one: its small turn of the gradient follows from the two tracks'
    lengths in a curve, not from a decision, so the line is checked once, where it is steepest."""
    ends = [i for i, vpi in enumerate(vpis) if not vpi.derived or i in (0, len(vpis) - 1)]
    return list(zip(ends, ends[1:], strict=False))


def _vertical_curves(vpis: Sequence[VPI], stations: np.ndarray, half: np.ndarray) -> list[list[int]]:
    """The VPIs of each vertical curve. Touching curves of a parallel track's derivation count as one, and
    its roundings of a joint of the plan (at most 2 m long, `parallel_profile`) as none."""
    found: list[list[int]] = []
    end, before = -math.inf, False
    for i in range(1, len(vpis) - 1):
        if vpis[i].radius is None:
            continue
        joined = float(stations[i] - half[i]) - end <= _TOUCH_M and (vpis[i].derived or before)
        if not joined or not found:
            found.append([])
        if not vpis[i].derived or 2.0 * float(half[i]) > 2.0 * JOINT_REACH_M + _TOUCH_M:
            found[-1].append(i)
        end, before = float(stations[i] + half[i]), vpis[i].derived
    return [pieces for pieces in found if pieces]


def _gradient(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    vertical = d.ev.alignment.vertical
    stations, half = vertical.pvi_stations, vertical.curve_half_lengths()
    for i, j in _grade_lines(d.ev.design.vpis):
        grade = max(vertical.grades[i:j], key=abs)
        a = float(stations[i] + half[i])
        b = float(stations[j] - half[j])
        if b - a <= TOLERANCE:
            continue
        speed = d.range_speed(a, b)
        limit = d.limit("gradient.max", "gradient.max", speed)
        value = abs(float(grade)) * 1000.0
        if limit is not None:
            d.measured("gradient.max", speed, value, limit, "‰", a, b)
        if limit is not None and value > limit + TOLERANCE:
            yield d.issue(
                "gradient.max",
                rule=d.rule("gradient.max", speed),
                s_from=a,
                s_to=b,
                value=value,
                limit=limit,
                unit="‰",
                vpi=i,
                vpi_next=j,
            )


def _vertical_radius(ctx: Context, design_id: str) -> Iterator[Issue]:
    d = _cached(ctx, design_id)
    vertical = d.ev.alignment.vertical
    stations, grades, half = vertical.pvi_stations, vertical.grades, vertical.curve_half_lengths()
    for pieces in _vertical_curves(d.ev.design.vpis, stations, half):
        change = {i: abs(float(grades[i] - grades[i - 1])) for i in pieces}
        bent = [i for i in pieces if half[i] > 0.0 and change[i] > 0.0]
        if not bent:
            continue
        i = min(bent, key=lambda k: 2.0 * float(half[k]) / change[k])
        a, b = float(stations[bent[0]] - half[bent[0]]), float(stations[bent[-1]] + half[bent[-1]])
        speed = d.range_speed(a, b)
        limit = d.limit("vertical_radius.min", "vertical_radius.min", speed)
        value = 2.0 * float(half[i]) / change[i]
        if limit is not None:
            d.measured("vertical_radius.min", speed, value, limit, "m", a, b)
        if limit is not None and value < limit - TOLERANCE:
            yield d.issue(
                "vertical_radius.min",
                rule=d.rule("vertical_radius.min", speed),
                s_from=a,
                s_to=b,
                value=value,
                limit=limit,
                unit="m",
                vpi=i,
            )


def _leg(ctx: Context, check: str, design_id: str) -> bool:
    """Whether the design is a junction's generated leg, reported then as not checked by the element-length
    check `check`: its geometry is the junction family's (ADR 0020, ADR 0021 §2)."""
    if view_leg(ctx.view, design_id) is None:
        return False
    ctx.not_checked(check, check, JUNCTION_GEOMETRY, (design_id,))
    return True


def _curve_length(ctx: Context, design_id: str) -> Iterator[Issue]:
    if _leg(ctx, "element_length.min_curve", design_id):
        return
    d = _cached(ctx, design_id)
    for curve in d.curves:
        speed = d.curve_speed(curve)
        limit = d.limit("element_length.min_curve", "element_length.min_curve", speed)
        value = curve.cs - curve.sc
        if limit is not None:
            d.measured("element_length.min_curve", speed, value, limit, "m", curve.sc, curve.cs)
        if limit is not None and value < limit - TOLERANCE:
            yield d.issue(
                "element_length.min_curve",
                rule=d.rule("element_length.min_curve", speed),
                s_from=curve.sc,
                s_to=curve.cs,
                value=value,
                limit=limit,
                unit="m",
                pi=curve.pi,
            )


def _straight_length(ctx: Context, design_id: str) -> Iterator[Issue]:
    if _leg(ctx, "element_length.min_straight", design_id):
        return
    d = _cached(ctx, design_id)
    for before, after in zip(d.curves, d.curves[1:], strict=False):
        if after.pi != before.pi + 1:
            continue
        a, b = before.st, after.ts
        speed = d.range_speed(a, b)
        limit = d.limit("element_length.min_straight", "element_length.min_straight", speed)
        value = b - a
        if limit is not None:
            d.measured("element_length.min_straight", speed, value, limit, "m", a, b)
        if limit is not None and value < limit - TOLERANCE:
            yield d.issue(
                "element_length.min_straight",
                rule=d.rule("element_length.min_straight", speed),
                s_from=a,
                s_to=b,
                value=value,
                limit=limit,
                unit="m",
                pi=before.pi,
                pi_next=after.pi,
            )


def _on_span(fn):
    """A check of this family reads one design: on a span, it runs only on the designs the span names."""

    def run(ctx: Context, design_id: str) -> Iterator[Issue]:
        if ctx.touches(design_id):
            yield from fn(ctx, design_id)

    return run


def _check(check_id: str, fn, limits: tuple[str, ...] | None = None) -> Check:
    return register(Check(check_id, FAMILY, _READS, limits or (check_id,), True, _on_span(fn)))


RADIUS = _check("radius.min", _radius)
CANT = _check("cant.max", _cant)
DEFICIENCY = _check("cant_deficiency.max", _deficiency)
EXCESS = _check("cant_excess.max", _excess, ("cant_excess.max", MIN_SPEED))
RAMP = _check("cant_ramp.max_gradient", _ramp)
GRADIENT = _check("gradient.max", _gradient)
VERTICAL_RADIUS = _check("vertical_radius.min", _vertical_radius)
CURVE_LENGTH = _check("element_length.min_curve", _curve_length)
STRAIGHT_LENGTH = _check("element_length.min_straight", _straight_length)


def _heading_kinks(ctx: Context, alignment_id: str) -> Iterator[Issue]:
    """One warning per heading kink of the imported alignment `alignment_id`: the derivation's own detection,
    so the check, the import and the derivation name the same kinks."""
    alignment = view_imports(ctx.view)[alignment_id]
    threshold = view_kink_deg(ctx.view)
    threshold = DEFAULT_KINK_DEG if threshold is None else threshold
    ctx.measured(KINK, "", None, threshold, least=False, unit="°", design=alignment_id)
    for kink in heading_kinks(alignment.horizontal, threshold):
        yield Issue.make(
            KINK,
            FAMILY,
            objects=(alignment_id,),
            s_from=kink.station_m,
            s_to=kink.station_m,
            value=kink.angle_deg,
            limit=threshold,
            unit="°",
            args={"design": alignment_id, "at": kink.station_m, "element": kink.index},
            severity="warning",
        )


HEADING_KINK = register(Check(KINK, FAMILY, _IMPORT_READS, (), False, _heading_kinks, IMPORT_SUBJECT))

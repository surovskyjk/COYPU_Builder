"""Derive an AlignmentDesign from an imported Alignment (ADR 0015 decision 7, D34 and D43).

The tangents are the straight elements. Each run of curve elements between two tangents becomes one PI: its
arc gives R, its spirals give the entry and exit transition lengths, and the PI is where the two tangents
meet. Two straights that continue in one direction with no curve between them are one tangent, so no PI is
made for them. VPIs come from the profile's grade lines and curve lengths (R = L / |Δg|), and a first or last
VPI within tolerance of the alignment's end is snapped to it. Cant comes from the curve cants, with explicit
ramp lengths and shapes measured from the source profile.

The derived design is then evaluated and compared with the import at dense stations. It is returned only when
every element converts and every deviation is inside its tolerance; otherwise the alignment stays
source-driven.

**Kinks (T-256).** A heading jump between two consecutive elements above `kink_deg` (0.01° by default, the
project's import setting) is a kink. A PI design has none: its tangents meet its curves without a jump. So an
alignment with kinks is refused before its PIs are solved, naming the first kink and the count, instead of a
deviation or an overlap the kink causes further on. Two straights that meet at an angle are not a kink: their
corner is a PI without a curve, which the design keeps exactly. The importers report the same kinks
(`kink_warning`) and the check `alignment.heading_kink` lists them.

**Tolerance (T-256).** The derivation records the position tolerance it was made with, and a tolerance above
the default adds a note naming it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from coypu_design.alignment import vertical_design
from coypu_design.alignment.alignment_design import (
    NO_TRANSITION,
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Infeasible,
    TransitionSpec,
    _build_horizontal,
    evaluate,
)
from coypu_design.alignment.pi_solver import CUBIC_LIMIT_DEG, turn_of, unit
from coypu_design.message_keys import MESSAGES
from coypu_kernel.geometry._common import CURVATURE_EPS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RampShape
from coypu_kernel.geometry.cubic_parabola import DEFLECTION_LIMIT_Q, projected_length_from_arc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.ids import new_id
from coypu_kernel.lrs import project_xy
from coypu_kernel.messages import MessageError, keyed, render

SAMPLE_STEP_M = 5.0
PROJECTION_CHUNK = 400
CANT_EPS_MM = 1e-9
RAMP_BISECTIONS = 60
SPIRAL_KINDS = ("clothoid", "bloss", "cubic_parabola")
DEFAULT_POS_TOL_M = 1e-3
DEFAULT_KINK_DEG = 0.01
"""The heading jump between two elements above which it is a kink, in degrees (T-256 contract 1)."""
KINKS_LISTED = 10
"""The most kinks the import warning names; the rest are counted."""


@dataclass(frozen=True)
class Kink:
    """A heading jump between element `index - 1` and element `index`, at the station where they meet."""

    index: int
    station_m: float
    angle_deg: float


def heading_kinks(horizontal: HorizontalAlignment, kink_deg: float = DEFAULT_KINK_DEG) -> tuple[Kink, ...]:
    """Every joint whose heading jumps by more than `kink_deg`, in station order. A joint of two straights is
    a corner, not a kink: a PI without a curve represents it."""
    segments = horizontal.segments
    found: list[Kink] = []
    for joint in horizontal.discontinuities():
        if segments[joint.index - 1].kind == "line" and segments[joint.index].kind == "line":
            continue
        angle = math.degrees(joint.heading_jump_rad)
        if angle > kink_deg:
            found.append(Kink(joint.index, float(horizontal.stations[joint.index]), angle))
    return tuple(found)


def kink_warning(kinks: tuple[Kink, ...], kink_deg: float = DEFAULT_KINK_DEG) -> MessageError:
    """The import's one warning for `kinks` (`alignment.heading_kink`): the first ten with their stations and
    angles, then how many more there are."""
    items = [
        render(MESSAGES, "alignment.heading_kink_item", {"station": k.station_m, "angle_deg": k.angle_deg})
        for k in kinks[:KINKS_LISTED]
    ]
    if len(kinks) > KINKS_LISTED:
        items.append(render(MESSAGES, "alignment.heading_kink_more", {"more": len(kinks) - KINKS_LISTED}))
    return keyed(
        MESSAGES, "alignment.heading_kink", count=len(kinks), threshold_deg=kink_deg, kinks=", ".join(items)
    )


def kink_refusal(kinks: tuple[Kink, ...], kink_deg: float = DEFAULT_KINK_DEG) -> MessageError:
    """The refusal of a derivation from an alignment with kinks (`design.derive_kinks`), naming the first."""
    first = kinks[0]
    return keyed(
        MESSAGES,
        "design.derive_kinks",
        count=len(kinks),
        threshold_deg=kink_deg,
        angle_deg=first.angle_deg,
        station=first.station_m,
    )


@dataclass(frozen=True)
class Deviation:
    position_m: float
    station_m: float
    height_m: float
    cant_mm: float = 0.0


@dataclass(frozen=True)
class Derivation:
    design: AlignmentDesign | None
    max_deviation: Deviation
    unrepresented: list[str]
    element_report: tuple[str, ...] = ()
    """Elements whose re-evaluation is outside tolerance, with their deviation and station-basis cause."""
    station_drift: float = 0.0
    """The rebuilt design's end station minus the source's (m): the length gained or lost in derivation."""
    notes: tuple[str, ...] = ()
    """Advisories that do not stop the derivation: a vertical curve with no change of grade, kept as a VPI
    without a curve, an imported cubic parabola past its deflection limit, and a position tolerance above the
    default."""
    tolerance_m: float = DEFAULT_POS_TOL_M
    """The position tolerance the derivation was made with (T-256)."""
    kinks: tuple[Kink, ...] = ()
    """The heading kinks that refused the derivation, in station order; empty otherwise."""
    refusal: MessageError | None = None
    """The keyed refusal of a derivation refused for its kinks (`design.derive_kinks`), else None."""


UNKNOWN = Deviation(math.inf, math.inf, math.inf, math.inf)


def _anchors(segments) -> tuple[list[tuple[np.ndarray, float]], list[tuple[int, int]], list[str]]:
    """Tangent anchors (a point and a heading each) and the segment range between consecutive anchors."""
    problems: list[str] = []
    line_idx = [i for i, seg in enumerate(segments) if seg.kind == "line"]
    if not line_idx:
        return [], [], ["the alignment has no straight element to take a tangent from"]
    if line_idx[-1] != len(segments) - 1:
        problems.append(
            f"element {line_idx[-1] + 1} ({segments[line_idx[-1] + 1].kind}) ends the alignment on a curve, "
            "which a PI design cannot end on"
        )
    anchors: list[tuple[np.ndarray, float]] = []
    ranges: list[tuple[int, int]] = []
    if line_idx[0] > 0:
        anchors.append((np.asarray(segments[0].start, dtype=np.float64), float(segments[0].heading_start)))
        ranges.append((0, line_idx[0]))
    for j, li in enumerate(line_idx):
        seg = segments[li]
        anchors.append((np.asarray(seg.start, dtype=np.float64), float(seg.heading_start)))
        if j + 1 < len(line_idx):
            ranges.append((li + 1, line_idx[j + 1]))
    return anchors, ranges, problems


def _intersect(a: tuple[np.ndarray, float], b: tuple[np.ndarray, float]) -> np.ndarray | None:
    ua, _ = unit(np.array([math.cos(a[1]), math.sin(a[1])]))
    ub, _ = unit(np.array([math.cos(b[1]), math.sin(b[1])]))
    denom = float(ua[0] * ub[1] - ua[1] * ub[0])
    if abs(denom) < 1e-12:
        return None
    w = b[0] - a[0]
    s = float(w[0] * ub[1] - w[1] * ub[0]) / denom
    return a[0] + s * ua


def _same_direction(a: tuple[np.ndarray, float], b: tuple[np.ndarray, float]) -> bool:
    return math.cos(a[1] - b[1]) > 0.0


def _turns_both_ways(group) -> bool:
    """Whether a run of curve elements holds arcs of both hands, with no straight between them."""
    return len({math.copysign(1.0, seg.curvature) for seg in group if seg.kind == "arc"}) > 1


def _transition_of(element) -> TransitionSpec:
    return TransitionSpec(element.kind, float(element.length)) if element is not None else NO_TRANSITION


def _curve_of(group) -> tuple[float, TransitionSpec, TransitionSpec] | str:
    """(R, entry, exit) for one run of curve elements, or the reason it cannot be a PI."""
    if sum(1 for seg in group if seg.kind == "arc") > 1:
        return (
            "two arcs meet with no spiral between them (a compound or reverse curve), "
            "which one PI cannot represent"
        )
    entry = exit_ = arc = None
    i = 0
    if (
        i < len(group)
        and group[i].kind in SPIRAL_KINDS
        and abs(group[i].curvature_start) < CURVATURE_EPS
        and abs(group[i].curvature_end) > CURVATURE_EPS
    ):
        entry = group[i]
        i += 1
    if i < len(group) and group[i].kind == "arc":
        arc = group[i]
        i += 1
    if (
        i < len(group)
        and group[i].kind in SPIRAL_KINDS
        and abs(group[i].curvature_end) < CURVATURE_EPS
        and abs(group[i].curvature_start) > CURVATURE_EPS
    ):
        exit_ = group[i]
        i += 1
    if i != len(group):
        kinds = ", ".join(seg.kind for seg in group)
        return f"the element run ({kinds}) is not spiral, arc, spiral"
    if arc is None:
        return "a spiral pair with no arc between two tangents"
    sigma = math.copysign(1.0, arc.curvature)
    if entry is not None and math.copysign(1.0, entry.curvature_end) != sigma:
        return "the entry spiral turns against its arc"
    if exit_ is not None and math.copysign(1.0, exit_.curvature_start) != sigma:
        return "the exit spiral turns against its arc"
    radius = 1.0 / abs(arc.curvature)
    entry_spec = _transition_of(entry)
    exit_spec = _transition_of(exit_)
    turn1 = turn_of(entry_spec.kind, entry_spec.length, radius) if entry is not None else 0.0
    turn2 = turn_of(exit_spec.kind, exit_spec.length, radius) if exit_ is not None else 0.0
    turn = arc.length / radius + turn1 + turn2
    if turn >= math.pi - CURVATURE_EPS:
        return (
            f"the curve turns {math.degrees(turn):.1f} degrees, which is 180 degrees or more; "
            "one PI cannot represent it"
        )
    return radius, entry_spec, exit_spec


def _pis_from(alignment: Alignment) -> tuple[list[PI], list[tuple[int, int]], list[str]]:
    """The PI list (start, inner PIs, end) and, per PI that carries a curve, (PI index, arc segment index).
    Collinear straights that continue through a point add no PI."""
    segments = alignment.horizontal.segments
    anchors, ranges, problems = _anchors(segments)
    if problems:
        return [], [], problems
    start = np.asarray(segments[0].start, dtype=np.float64)
    end = np.asarray(segments[-1].end, dtype=np.float64)
    pis = [PI(float(start[0]), float(start[1]), None)]
    curves: list[tuple[int, int]] = []
    for j, (lo, hi) in enumerate(ranges):
        group = segments[lo:hi]
        if _turns_both_ways(group):
            return (
                [],
                [],
                [
                    f"PI {len(pis)} sits between two curves turning opposite ways with no straight "
                    "between them: "
                    "a reverse curve needs a PI on its common tangent"
                ],
            )
        point = _intersect(anchors[j], anchors[j + 1])
        if point is None:
            if not group and _same_direction(anchors[j], anchors[j + 1]):
                continue
            return [], [], [f"the tangents at PI {len(pis)} are parallel: there is no corner to take"]
        if not group:
            pis.append(PI(float(point[0]), float(point[1]), None))
            continue
        parsed = _curve_of(group)
        if isinstance(parsed, str):
            return [], [], [f"PI {len(pis)}: {parsed}"]
        radius, entry_spec, exit_spec = parsed
        arc_at = lo + next(i for i, seg in enumerate(group) if seg.kind == "arc")
        pis.append(PI(float(point[0]), float(point[1]), radius, entry_spec, exit_spec))
        curves.append((len(pis) - 1, arc_at))
    pis.append(PI(float(end[0]), float(end[1]), None))
    return pis, curves, []


def _snap_ends(stations: list[float], s0: float, s1: float, sta_tol: float, sta_rel: float) -> list[float]:
    """Snap the first VPI to the start and the last to the end when they are within the station allowance."""
    out = list(stations)
    if len(out) >= 2 and abs(out[0] - s0) <= sta_tol:
        out[0] = s0
    if len(out) >= 2 and abs(out[-1] - s1) <= sta_tol + sta_rel * abs(s1 - s0):
        out[-1] = s1
    return out


def _cant_at(alignment: Alignment, s: float) -> float:
    return float(alignment.cant.cant(s)[0])


def _knot_before(alignment: Alignment, sc: float) -> float | None:
    """The station where the cant ramp ending at `sc` starts: the nearest station of the source profile before
    `sc` with no cant. The profile's own knots give it exactly; None when there is no such station."""
    stations, cant = alignment.cant.stations, alignment.cant.cant_mm
    k = int(np.searchsorted(stations, sc, side="left")) - 1
    while k >= 0 and cant[k] > CANT_EPS_MM:
        k -= 1
    return float(stations[k]) if k >= 0 else None


def _knot_after(alignment: Alignment, cs: float) -> float | None:
    """The station where the cant ramp starting at `cs` ends: the nearest station of the source profile after
    `cs` with no cant. None when there is no such station."""
    stations, cant = alignment.cant.stations, alignment.cant.cant_mm
    k = int(np.searchsorted(stations, cs, side="right"))
    while k < len(stations) and cant[k] > CANT_EPS_MM:
        k += 1
    return float(stations[k]) if k < len(stations) else None


def _shape_between(alignment: Alignment, a: float, b: float) -> str:
    """The source profile's shape for the interval covering the midpoint of [a, b], as "linear" or "bloss". A
    profile without ramp shapes is all linear."""
    shapes = alignment.cant.ramp_shapes
    if shapes is None:
        return "linear"
    k = int(np.searchsorted(alignment.cant.stations, 0.5 * (a + b), side="right")) - 1
    if not 0 <= k < len(shapes):
        return "linear"
    return RampShape(shapes[k]).value


def _ramp_in(alignment: Alignment, sc: float, longest: float) -> float | None:
    """Length of the cant ramp ending at station `sc`: sc minus the start of the zero-cant run before it, read
    from the profile's knots. Bisected only when the profile has no such knot within `longest`."""
    knot = _knot_before(alignment, sc)
    if knot is not None and sc - knot <= longest:
        return sc - knot
    lo, hi = sc - longest, sc
    if _cant_at(alignment, lo) > CANT_EPS_MM:
        return None
    for _ in range(RAMP_BISECTIONS):
        mid = 0.5 * (lo + hi)
        if _cant_at(alignment, mid) > CANT_EPS_MM:
            hi = mid
        else:
            lo = mid
    return sc - lo


def _ramp_out(alignment: Alignment, cs: float, longest: float) -> float | None:
    """Length of the cant ramp starting at station `cs`: the end of the zero-cant run after it, minus cs, read
    from the profile's knots. Bisected only when the profile has no such knot within `longest`."""
    knot = _knot_after(alignment, cs)
    if knot is not None and knot - cs <= longest:
        return knot - cs
    lo, hi = cs, cs + longest
    if _cant_at(alignment, hi) > CANT_EPS_MM:
        return None
    for _ in range(RAMP_BISECTIONS):
        mid = 0.5 * (lo + hi)
        if _cant_at(alignment, mid) > CANT_EPS_MM:
            lo = mid
        else:
            hi = mid
    return hi - cs


def _cants(alignment: Alignment, curves: list[tuple[int, int]]) -> list[CurveCant]:
    """One CurveCant per curve with cant, its ramps measured explicitly from the source profile."""
    h = alignment.horizontal
    out: list[CurveCant] = []
    for pi_index, arc_at in curves:
        sc = float(h.stations[arc_at])
        cs = float(h.stations[arc_at + 1])
        value = _cant_at(alignment, 0.5 * (sc + cs))
        if value <= CANT_EPS_MM:
            continue
        longest = max(1000.0, 4.0 * (cs - sc))
        ramp_in = _ramp_in(alignment, sc, longest)
        ramp_out = _ramp_out(alignment, cs, longest)
        shape_in = _shape_between(alignment, sc - ramp_in, sc) if ramp_in is not None else "linear"
        shape_out = _shape_between(alignment, cs, cs + ramp_out) if ramp_out is not None else "linear"
        out.append(CurveCant(pi_index, value, (ramp_in, shape_in), (ramp_out, shape_out)))
    return out


def derive(
    alignment: Alignment,
    *,
    pos_tol: float = DEFAULT_POS_TOL_M,
    sta_tol: float = 1e-3,
    sta_rel: float = 1e-7,
    h_tol: float = 1e-4,
    id: str | None = None,
    kink_deg: float | None = None,
) -> Derivation:
    """Derive the design of `alignment`, or return None with the reasons.

    Tolerances are metres, except h_tol, which is metres of height and, for cant, millimetres scaled from it.
    A station deviation is allowed sta_tol + sta_rel * (distance from the alignment start). `id` names the
    design; it defaults to a new one. An element sequence a PI design cannot express is reported first; then
    an alignment with a heading kink above `kink_deg` (None: `DEFAULT_KINK_DEG`) is refused before its PIs
    are solved.
    """
    pis, curves, unrepresented = _pis_from(alignment)
    if unrepresented:
        return Derivation(None, UNKNOWN, unrepresented, tolerance_m=pos_tol)
    threshold = DEFAULT_KINK_DEG if kink_deg is None else float(kink_deg)
    kinks = heading_kinks(alignment.horizontal, threshold)
    if kinks:
        refusal = kink_refusal(kinks, threshold)
        return Derivation(None, UNKNOWN, [refusal.message], tolerance_m=pos_tol, kinks=kinks, refusal=refusal)

    s0 = alignment.station_start
    stations, heights, radii, kinds = vertical_design.derive_vpis(alignment.vertical)
    radii, flat_curves = _without_flat_curves(radii)

    shape = AlignmentDesign(
        id=id if id is not None else new_id().hex,
        name=alignment.name,
        mode=alignment.mode,
        station_start=s0,
        pis=tuple(pis),
        vpis=(),
        cant=tuple(_cants(alignment, curves)),
        pivot=alignment.cant.pivot,
        gauge_mm=alignment.cant.gauge_mm,
        base_mm=alignment.cant.superelevation_base_mm,
    )
    probe = _build_horizontal(shape)
    design_end = probe.horizontal.station_end if probe.horizontal is not None else alignment.station_end
    stations = _snap_ends(stations, s0, design_end, sta_tol, sta_rel)
    design = replace(
        shape,
        vpis=tuple(
            VPI(s, hgt, r, kind) for s, hgt, r, kind in zip(stations, heights, radii, kinds, strict=True)
        ),
    )
    try:
        rebuilt = evaluate(design)
    except Infeasible as exc:
        return Derivation(None, UNKNOWN, [item.sentence for item in exc.items], tolerance_m=pos_tol)

    result = _compare(alignment, rebuilt, design, pos_tol, sta_tol, sta_rel, h_tol)
    loose = _tolerance_notes(pos_tol) if result.design is not None else []
    notes = (*flat_curves, *_cubic_limit_notes(design), *loose)
    return replace(result, notes=notes, tolerance_m=pos_tol)


def _tolerance_notes(pos_tol: float) -> list[str]:
    """A note naming a position tolerance above the default (T-256 contract 2): the design may then lie that
    far from its import."""
    if pos_tol <= DEFAULT_POS_TOL_M * (1.0 + 1e-9):
        return []
    args = {"tolerance_mm": pos_tol * 1e3, "default_mm": DEFAULT_POS_TOL_M * 1e3}
    return [render(MESSAGES, "design.derive_tolerance_note", args)]


def _without_flat_curves(radii: list[float | None]) -> tuple[list[float | None], list[str]]:
    """A curve whose two grades are equal has an infinite radius: it is the straight grade itself (F291). Its
    VPI is kept without the curve, and a note names it; the comparison that follows proves the profile
    unchanged within `h_tol`."""
    kept: list[float | None] = []
    notes: list[str] = []
    for i, r in enumerate(radii):
        if r is not None and not math.isfinite(r):
            kept.append(None)
            notes.append(f"VPI {i} has a curve with no change of grade; kept as a VPI without a curve")
        else:
            kept.append(r)
    return kept, notes


def _cubic_limit_notes(design: AlignmentDesign) -> list[str]:
    """One note per cubic parabola transition past the deflection limit. The import reported it already; the
    derivation keeps it so that the design reproduces the source."""
    notes: list[str] = []
    for k, pi in enumerate(design.pis):
        if pi.radius is None:
            continue
        for label, spec in (("entry", pi.entry), ("exit", pi.exit)):
            if spec.kind != "cubic_parabola" or spec.length <= 0.0:
                continue
            q = projected_length_from_arc(spec.length, pi.radius) / (2.0 * pi.radius)
            if q > DEFLECTION_LIMIT_Q:
                deg = math.degrees(math.atan(q))
                notes.append(
                    f"PI {k} has a cubic parabola {label} transition that ends at a deflection of {deg:.2f} "
                    f"degrees, above the {CUBIC_LIMIT_DEG:.2f} degree limit; derived as imported"
                )
    return notes


def _compare(
    source: Alignment,
    rebuilt: Alignment,
    design: AlignmentDesign,
    pos_tol: float,
    sta_tol: float,
    sta_rel: float,
    h_tol: float,
) -> Derivation:
    s = _sample_stations(source)
    src_xy = source.horizontal.point(s)
    src_h = source.vertical.elevation(s)
    src_cant = source.cant.cant(s)
    new_s = np.empty_like(s)
    for lo in range(0, len(s), PROJECTION_CHUNK):
        chunk = slice(lo, lo + PROJECTION_CHUNK)
        new_s[chunk], _ = project_xy(rebuilt, src_xy[chunk])
    new_xy = rebuilt.horizontal.point(new_s)
    pos = np.hypot(*(src_xy - new_xy).T)
    sta = np.abs(new_s - s)
    hgt = np.abs(src_h - rebuilt.vertical.elevation(new_s))
    cant_mm = np.abs(src_cant - rebuilt.cant.cant(new_s))
    worst = Deviation(float(pos.max()), float(sta.max()), float(hgt.max()), float(cant_mm.max()))
    drift = float(rebuilt.station_end - source.station_end)

    allowance = sta_tol + sta_rel * np.abs(s - source.station_start)
    within = (
        worst.position_m <= pos_tol
        and bool(np.all(sta <= allowance))
        and worst.height_m <= h_tol
        and worst.cant_mm <= h_tol * 1000.0
    )
    if within:
        return Derivation(design, worst, [], (), drift)
    geometry_ok = worst.position_m <= pos_tol and bool(np.all(sta <= allowance)) and worst.height_m <= h_tol
    unrepresented = [_cant_sentence(s, cant_mm, h_tol * 1000.0)] if geometry_ok else []
    return Derivation(
        None,
        worst,
        unrepresented,
        tuple(_element_report(source, s, pos, sta, hgt, cant_mm, pos_tol, sta_tol, h_tol)),
        drift,
    )


def _cant_sentence(s: np.ndarray, cant_mm: np.ndarray, tol_mm: float) -> str:
    """The sentence for a cant that alone defeats the derivation: the run of stations it is off over, and the
    largest deviation in it."""
    idx = int(np.argmax(cant_mm))
    off = cant_mm > tol_mm
    first = last = idx
    while first > 0 and off[first - 1]:
        first -= 1
    while last < len(s) - 1 and off[last + 1]:
        last += 1
    return (
        f"the cant between {s[first]:.1f} m and {s[last]:.1f} m does not follow a ramp-and-plateau shape "
        f"({cant_mm[idx]:.1f} mm off at {s[idx]:.1f} m)"
    )


def _sample_stations(alignment: Alignment) -> np.ndarray:
    h = alignment.horizontal
    s0, s1 = alignment.station_start, alignment.station_end
    grid = np.arange(s0, s1, SAMPLE_STEP_M)
    key = np.concatenate([h.stations, alignment.vertical.key_stations(), alignment.cant.key_stations()])
    key = key[(key >= s0) & (key <= s1)]
    return np.unique(np.concatenate([grid, key, [s1]]))


def _element_report(
    source: Alignment,
    s: np.ndarray,
    pos: np.ndarray,
    sta: np.ndarray,
    hgt: np.ndarray,
    cant_mm: np.ndarray,
    pos_tol: float,
    sta_tol: float,
    h_tol: float,
) -> list[str]:
    h = source.horizontal
    index = h.segment_index(s)
    span_error = [seg.length - (h.stations[i + 1] - h.stations[i]) for i, seg in enumerate(h.segments)]
    drift = np.concatenate([[0.0], np.cumsum(span_error)])
    lines = []
    for i in np.unique(index):
        sel = index == i
        p, t, z = float(pos[sel].max()), float(sta[sel].max()), float(hgt[sel].max())
        c = float(cant_mm[sel].max())
        if p <= pos_tol and t <= sta_tol and z <= h_tol and c <= h_tol * 1000.0:
            continue
        seg = h.segments[int(i)]
        lines.append(
            f"element {int(i)} ({seg.kind}, station {float(h.stations[i]):.3f} m): "
            f"position {p * 1e3:.4f} mm, station {t * 1e3:.4f} mm, height {z * 1e3:.4f} mm, cant {c:.4f} mm; "
            f"its length differs from its station span by {span_error[int(i)] * 1e3:+.4f} mm "
            f"and the span drift before it is {drift[int(i)] * 1e3:+.4f} mm"
        )
    return lines

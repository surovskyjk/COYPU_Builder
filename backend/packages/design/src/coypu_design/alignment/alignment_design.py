"""AlignmentDesign: the authored source of an alignment by PIs and VPIs (ADR 0015), and its evaluator.

`evaluate` turns a design into today's `Alignment`, so `lrs`, frames and the goldens see no difference. The
evaluation is built per PI: each PI contributes the straight that leads to its curve and the curve itself
(`_Unit`). A unit depends only on its neighbouring PIs, so `reevaluate` rebuilds the units near a changed PI
and keeps the rest bit for bit. An edit's changed span is read from the units that differ (`_changed_ranges`),
widened to the profile and cant it touches (`_profile_extent`).

Feasibility is reported, not raised, by the builders. `evaluate` raises `Infeasible` with every item, each
naming a PI or VPI index and a sentence.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final, Literal

import numpy as np

from coypu_design.alignment import cant_design, pi_solver, vertical_design
from coypu_design.message_keys import MESSAGES
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import CantProfile, RotationPivot
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.messages import Sentence, said
from coypu_kernel.modes import Mode

TRANSITION_KINDS: Final = ("none", "clothoid", "cubic_parabola", "bloss")
CANT_SHAPES: Final = (None, "linear", "bloss")
VPI_KINDS: Final = ("circular", "parabolic")
LOCK_POSITION: Final = "position"
LOCK_RADIUS: Final = "radius"
LOCK_TRANSITION_LENGTHS: Final = "transition_lengths"
KNOWN_LOCKS: Final = frozenset({LOCK_POSITION, LOCK_RADIUS, LOCK_TRANSITION_LENGTHS})

Element = Literal["PI", "VPI", "CANT"]


@dataclass(frozen=True)
class TransitionSpec:
    kind: str
    length: float

    def __post_init__(self):
        if self.kind not in TRANSITION_KINDS:
            raise ValueError(f"unknown transition kind {self.kind!r}")
        object.__setattr__(self, "length", float(self.length))


NO_TRANSITION: Final = TransitionSpec("none", 0.0)


@dataclass(frozen=True)
class PI:
    e: float
    n: float
    radius: float | None
    entry: TransitionSpec = NO_TRANSITION
    exit: TransitionSpec = NO_TRANSITION
    locks: frozenset[str] = frozenset()

    def __post_init__(self):
        object.__setattr__(self, "e", float(self.e))
        object.__setattr__(self, "n", float(self.n))
        if self.radius is not None:
            object.__setattr__(self, "radius", float(self.radius))
        locks = frozenset(self.locks)
        if not locks <= KNOWN_LOCKS:
            raise ValueError(f"unknown locks {sorted(locks - KNOWN_LOCKS)}")
        object.__setattr__(self, "locks", locks)


@dataclass(frozen=True)
class VPI:
    station: float
    height: float
    radius: float | None = None
    kind: str = "circular"
    """A label for exchange: "circular" (radius-parametrised) or "parabolic" (a ParaCurve). Evaluation is the
    same for both."""
    derived: bool = False
    """Whether the derivation of a parallel track set this point, not the designer (T-309, F495). Evaluation
    does not read it."""

    def __post_init__(self):
        object.__setattr__(self, "station", float(self.station))
        object.__setattr__(self, "height", float(self.height))
        if self.radius is not None:
            object.__setattr__(self, "radius", float(self.radius))
        if self.kind not in VPI_KINDS:
            raise ValueError(f"unknown VPI kind {self.kind!r}")


Ramp = tuple[float | None, str | None]
"""(length, shape): None length follows the transition, None shape matches the transition."""


@dataclass(frozen=True)
class CurveCant:
    pi_index: int
    cant_mm: float
    ramp_in: Ramp = (None, None)
    ramp_out: Ramp = (None, None)

    def __post_init__(self):
        object.__setattr__(self, "cant_mm", float(self.cant_mm))
        for ramp in (self.ramp_in, self.ramp_out):
            if ramp[1] not in CANT_SHAPES:
                raise ValueError(f"unknown ramp shape {ramp[1]!r}")


@dataclass(frozen=True)
class ChainageBreak:
    station: float
    back: float
    ahead: float


@dataclass(frozen=True)
class AlignmentDesign:
    id: str
    name: str
    mode: Mode
    station_start: float
    pis: tuple[PI, ...]
    vpis: tuple[VPI, ...]
    cant: tuple[CurveCant, ...] = ()
    chainage_breaks: tuple[ChainageBreak, ...] = ()
    pivot: RotationPivot = RotationPivot.LOW_RAIL
    gauge_mm: float = 1435.0
    base_mm: float = 1500.0

    def __post_init__(self):
        object.__setattr__(self, "pis", tuple(self.pis))
        object.__setattr__(self, "vpis", tuple(self.vpis))
        object.__setattr__(self, "cant", tuple(self.cant))
        object.__setattr__(self, "chainage_breaks", tuple(self.chainage_breaks))
        object.__setattr__(self, "station_start", float(self.station_start))
        if len(self.pis) < 2:
            raise ValueError("a design needs a start PI and an end PI")


Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class Issue:
    element: Element
    index: int
    sentence: str
    severity: Severity = "error"
    """An "error" refuses the design. A "warning" is built as designed and carried by the evaluation."""
    key: str = ""  # the message key of `sentence` (ADR 0019); "" while it is not keyed
    args: Mapping[str, Any] = field(default_factory=dict)  # the raw named values of `key`

    def __post_init__(self) -> None:
        """A `Sentence` brings its key and its values; the issue keeps its plain text."""
        if isinstance(self.sentence, Sentence):
            object.__setattr__(self, "key", self.sentence.key)
            values = self.sentence.message_args.items()
            # a value of a numpy type goes to the wire as the plain number it is
            plain = {name: value.item() if hasattr(value, "item") else value for name, value in values}
            object.__setattr__(self, "args", plain)
            object.__setattr__(self, "sentence", str(self.sentence))


class Infeasible(Exception):
    """A design that cannot be evaluated. `items` lists every reason, each with its PI or VPI index."""

    def __init__(self, items):
        self.items: tuple[Issue, ...] = tuple(items)
        super().__init__("; ".join(item.sentence for item in self.items) or "infeasible design")


class LockedEdit(ValueError):
    """An edit that would change a locked property of a PI."""


@dataclass(frozen=True)
class EditSpan:
    """The changed span of one alignment (ADR 0015 §6): `before` and `after` are (s0, s1) in stations, and
    everything beyond `before[1]` moves by `delta`, the change in length."""

    alignment_id: str
    before: tuple[float, float]
    after: tuple[float, float]
    delta: float


@dataclass(frozen=True)
class _Solve:
    radius: float | None
    t1: float
    t2: float
    sigma: float
    deflection: float
    entry_kind: str
    exit_kind: str
    l1: float
    l2: float
    arc: float
    valid: bool
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True)
class _Unit:
    """The straight leading to PI k, then PI k's curve. `pre_count` is 1 when the straight exists; the curve
    flags say which of the entry, arc and exit elements were built."""

    segments: tuple = ()
    pre_count: int = 0
    entry: int = 0
    arc: int = 0
    exit: int = 0
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True)
class _Horizontal:
    solves: tuple[_Solve, ...]
    units: tuple[_Unit, ...]
    offsets: tuple[int, ...]
    issues: tuple[Issue, ...]
    horizontal: HorizontalAlignment | None
    warnings: tuple[Issue, ...] = ()


@dataclass(frozen=True)
class Evaluation:
    design: AlignmentDesign
    horizontal: _Horizontal
    alignment: Alignment
    cant_windows: tuple[cant_design.CantWindow, ...] = field(default=())

    @property
    def warnings(self) -> tuple[Issue, ...]:
        """What the evaluation builds past its errors: each warning names its PI (a cubic parabola past its
        end-deflection limit). An infeasible design raises `Infeasible` instead, so it has no evaluation."""
        return self.horizontal.warnings


@dataclass(frozen=True)
class EditResult:
    """An edited design, its changed span, and its evaluation (so the next edit can start from it)."""

    design: AlignmentDesign
    span: EditSpan
    evaluation: Evaluation


def _pair_overlap_sentence(k: int, m: int, over: float) -> Sentence:
    """The tangent between PI k and PI k+1 is too short for both curve ends; the sentence gives the fix."""
    over = round(over, 1) if over >= 0.05 else max(round(over, 4), 0.0001)  # never "0.0 m" (T-309)
    if k == 0:
        return said(MESSAGES, "design.curve_past_start", pi=k + 1, over=over)
    if k + 1 == m - 1:
        return said(MESSAGES, "design.curve_past_end", pi=k, over=over)
    return said(MESSAGES, "design.curves_overlap", pi=k, next=k + 1, over=over)


def _length_issue(k: int, label: str, spec: TransitionSpec) -> Issue | None:
    if not (math.isfinite(spec.length) and spec.length >= 0.0):
        return Issue(
            "PI",
            k,
            said(MESSAGES, "design.transition_length", end=label, pi=k, length=spec.length),
        )
    return None


def _transition(spec: TransitionSpec) -> tuple[str, float]:
    """(kind, length) of a transition that is built; a transition of zero length is none."""
    if spec.kind == "none" or spec.length <= 0.0:
        return "none", 0.0
    return spec.kind, spec.length


def _solve(k: int, points: np.ndarray, pis: tuple[PI, ...]) -> _Solve:
    m = len(pis)
    pi = pis[k]
    if k == 0 or k == m - 1:
        end = "start" if k == 0 else "end"
        issues = []
        if pi.radius is not None:
            issues.append(Issue("PI", k, said(MESSAGES, "design.end_point_curve", pi=k, end=end)))
        if pi.entry.length != 0.0 or pi.exit.length != 0.0:
            issues.append(Issue("PI", k, said(MESSAGES, "design.end_point_transitions", pi=k, end=end)))
        return _Solve(None, 0.0, 0.0, 1.0, 0.0, "none", "none", 0.0, 0.0, 0.0, not issues, tuple(issues))

    u_in, _ = pi_solver.unit(points[k] - points[k - 1])
    u_out, _ = pi_solver.unit(points[k + 1] - points[k])
    sigma, turn = pi_solver.deflection(u_in, u_out)
    if pi.radius is None:
        issues = []
        if pi.entry.length != 0.0 or pi.exit.length != 0.0:
            issues.append(Issue("PI", k, said(MESSAGES, "design.transitions_without_radius", pi=k)))
        return _Solve(None, 0.0, 0.0, sigma, turn, "none", "none", 0.0, 0.0, 0.0, not issues, tuple(issues))

    issues = []
    for label, spec in (("entry", pi.entry), ("exit", pi.exit)):
        bad = _length_issue(k, label, spec)
        if bad is not None:
            issues.append(bad)
        elif spec.kind == "none" and spec.length != 0.0:
            issues.append(
                Issue(
                    "PI",
                    k,
                    said(MESSAGES, "design.length_without_transition", pi=k, end=label, length=spec.length),
                )
            )
    if issues:
        return _Solve(pi.radius, 0.0, 0.0, sigma, turn, "none", "none", 0.0, 0.0, 0.0, False, tuple(issues))
    entry_kind, l1 = _transition(pi.entry)
    exit_kind, l2 = _transition(pi.exit)
    problem = pi_solver.curve_problem(
        f"PI {k}", pi.radius, l1, l2, turn, entry_kind=entry_kind, exit_kind=exit_kind
    )
    if problem is not None:
        return _Solve(
            pi.radius, 0.0, 0.0, sigma, turn, "none", "none", 0.0, 0.0, 0.0, False, (Issue("PI", k, problem),)
        )
    t1, t2 = pi_solver.tangent_lengths(pi.radius, l1, l2, turn, entry_kind, exit_kind)
    arc = pi_solver.arc_length(pi.radius, l1, l2, turn, entry_kind=entry_kind, exit_kind=exit_kind)
    warnings: list[Issue] = []
    for label, kind, length in (("entry", entry_kind, l1), ("exit", exit_kind, l2)):
        text = (
            pi_solver.cubic_warning(f"PI {k}", label, length, pi.radius) if kind == "cubic_parabola" else None
        )
        if text is not None:
            warnings.append(Issue("PI", k, text, "warning"))
    return _Solve(pi.radius, t1, t2, sigma, turn, entry_kind, exit_kind, l1, l2, arc, True, tuple(warnings))


def _unit(k: int, points: np.ndarray, solves: tuple[_Solve, ...] | list[_Solve], m: int) -> _Unit:
    prev, cur = solves[k - 1], solves[k]
    if not (prev.valid and cur.valid):
        return _Unit()
    vector = points[k] - points[k - 1]
    u, dist = pi_solver.unit(vector)
    heading = pi_solver.heading_of(u)
    length = dist - prev.t2 - cur.t1
    if length < -pi_solver.SEGMENT_EPS_M:
        over = -length
        return _Unit(issues=(Issue("PI", k - 1, _pair_overlap_sentence(k - 1, m, over)),))
    segments: list = []
    pre = 0
    if length > pi_solver.SEGMENT_EPS_M:
        start = points[k - 1] + prev.t2 * u
        segments.append(Line(float(start[0]), float(start[1]), heading, float(length)))
        pre = 1
    if cur.radius is None:
        return _Unit(tuple(segments), pre)
    ts = points[k] - cur.t1 * u
    curve, _ = pi_solver.curve_chain(
        float(ts[0]),
        float(ts[1]),
        heading,
        cur.radius,
        cur.sigma,
        (cur.entry_kind, cur.l1),
        (cur.exit_kind, cur.l2),
        cur.arc,
    )
    segments.extend(curve)
    return _Unit(
        tuple(segments),
        pre,
        int(cur.l1 > 0.0),
        int(cur.arc > pi_solver.SEGMENT_EPS_M),
        int(cur.l2 > 0.0),
    )


def _build_horizontal(
    design: AlignmentDesign,
    prev: _Horizontal | None = None,
    changed: list[int] | None = None,
) -> _Horizontal:
    pis = design.pis
    m = len(pis)
    non_finite = [
        Issue("PI", k, said(MESSAGES, "design.pi_not_finite", pi=k))
        for k, p in enumerate(pis)
        if not (math.isfinite(p.e) and math.isfinite(p.n))
    ]
    if non_finite:
        return _Horizontal((), (), (), tuple(non_finite), None)
    points = np.array([[p.e, p.n] for p in pis], dtype=np.float64)
    gaps = np.hypot(*np.diff(points, axis=0).T)
    coincident = [
        Issue("PI", k, said(MESSAGES, "design.pis_at_one_point", pi=k, next=k + 1))
        for k in range(m - 1)
        if gaps[k] <= pi_solver.SEGMENT_EPS_M
    ]
    if coincident:
        return _Horizontal((), (), (), tuple(coincident), None)

    if prev is None or changed is None or len(prev.solves) != m:
        dirty = list(range(m))
        solves: list[_Solve | None] = [None] * m
        units: list[_Unit | None] = [None] * m
    else:
        dirty = sorted({k for c in changed for k in range(c - 2, c + 4) if 0 <= k < m})
        solves = list(prev.solves)
        units = list(prev.units)
    for k in dirty:
        solves[k] = _solve(k, points, pis)
    final_solves = tuple(solves)  # type: ignore[arg-type]
    for k in dirty:
        units[k] = _Unit() if k == 0 else _unit(k, points, final_solves, m)
    final_units = tuple(units)  # type: ignore[arg-type]

    found = [i for s in final_solves for i in s.issues]
    found.extend(i for u in final_units for i in u.issues)
    errors = tuple(i for i in found if i.severity == "error")
    warnings = tuple(i for i in found if i.severity == "warning")
    offsets = [0] * (m + 1)
    total = 0
    for k in range(m):
        offsets[k] = total
        total += len(final_units[k].segments)
    offsets[m] = total
    if errors:
        return _Horizontal(final_solves, final_units, tuple(offsets), errors, None)
    segments = tuple(seg for unit in final_units for seg in unit.segments)
    horizontal = HorizontalAlignment(segments, station_start=design.station_start)
    return _Horizontal(final_solves, final_units, tuple(offsets), (), horizontal, warnings)


def _cant_windows(
    design: AlignmentDesign, h: _Horizontal
) -> tuple[list[cant_design.CantWindow], list[Issue]]:
    windows: list[cant_design.CantWindow] = []
    issues: list[Issue] = []
    m = len(design.pis)
    seen: set[int] = set()
    hz = h.horizontal
    assert hz is not None
    for c in design.cant:
        k = c.pi_index
        if not 0 < k < m - 1:
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_not_inner", pi=k)))
            continue
        solve = h.solves[k]
        if solve.radius is None:
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_without_curve", pi=k)))
            continue
        if k in seen:
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_twice", pi=k)))
            continue
        seen.add(k)
        if not math.isfinite(c.cant_mm):
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_not_finite", pi=k)))
            continue
        if c.cant_mm < 0.0:
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_negative", pi=k)))
            continue
        if abs(c.cant_mm) >= design.base_mm:
            issues.append(
                Issue(
                    "CANT",
                    k,
                    said(MESSAGES, "design.cant_too_large", pi=k, cant=c.cant_mm, base=design.base_mm),
                )
            )
            continue
        unit = h.units[k]
        ts_index = h.offsets[k] + unit.pre_count
        sc_index = ts_index + unit.entry
        cs_index = sc_index + unit.arc
        sc = float(hz.stations[sc_index])
        cs = float(hz.stations[cs_index])
        length_in = c.ramp_in[0] if c.ramp_in[0] is not None else solve.l1
        length_out = c.ramp_out[0] if c.ramp_out[0] is not None else solve.l2
        if not (math.isfinite(length_in) and math.isfinite(length_out)):
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_ramps_not_finite", pi=k)))
            continue
        if length_in < 0.0 or length_out < 0.0:
            issues.append(Issue("CANT", k, said(MESSAGES, "design.cant_ramps_negative", pi=k)))
            continue
        windows.append((k, c.cant_mm, sc - length_in, sc, cs, cs + length_out))
    return windows, issues


def _ramp_shapes(h: _Horizontal, cants: tuple[CurveCant, ...]) -> dict[int, tuple[str, str]]:
    """Each cant setting's ramp shapes with None resolved (ADR 0015): a ramp follows the transition at its
    end, so a Bloss transition takes a Bloss ramp and clothoid, cubic parabola or none take a linear one. An
    explicit "linear" or "bloss" overrides the transition."""

    def resolved(shape: str | None, kind: str) -> str:
        if shape is not None:
            return shape
        return "bloss" if kind == "bloss" else "linear"

    shapes: dict[int, tuple[str, str]] = {}
    for c in cants:
        k = c.pi_index
        if 0 <= k < len(h.solves):
            entry, exit_ = h.solves[k].entry_kind, h.solves[k].exit_kind
            shapes[k] = (resolved(c.ramp_in[1], entry), resolved(c.ramp_out[1], exit_))
    return shapes


def _finish(design: AlignmentDesign, h: _Horizontal) -> Evaluation:
    issues = list(h.issues)
    stations = [v.station for v in design.vpis]
    heights = [v.height for v in design.vpis]
    radii = [v.radius for v in design.vpis]
    kinds = [v.kind for v in design.vpis]
    s1 = h.horizontal.station_end if h.horizontal is not None else None
    vertical, vissues = vertical_design.build_vertical(
        stations, heights, radii, design.station_start, s1, kinds
    )
    issues.extend(
        Issue("VPI", i, error.message, key=error.key, args=error.message_args) for i, error in vissues
    )
    windows: list[cant_design.CantWindow] = []
    cant_profile: CantProfile | None = None
    if h.horizontal is not None:
        windows, cissues = _cant_windows(design, h)
        issues.extend(cissues)
        cant_profile, profile_issues = cant_design.build_cant(
            windows,
            design.station_start,
            h.horizontal.station_end,
            design.gauge_mm,
            design.base_mm,
            design.pivot,
            ramp_shapes=_ramp_shapes(h, design.cant),
        )
        issues.extend(Issue("CANT", i, text) for i, text in profile_issues)
    if issues or h.horizontal is None or vertical is None or cant_profile is None:
        raise Infeasible(issues)
    alignment = Alignment(h.horizontal, vertical, cant_profile, name=design.name, mode=design.mode)
    return Evaluation(design, h, alignment, tuple(windows))


def evaluate_full(design: AlignmentDesign) -> Evaluation:
    """Evaluate every PI, VPI and cant setting. Raises `Infeasible` when any of them cannot be built."""
    return _finish(design, _build_horizontal(design))


def evaluate(design: AlignmentDesign) -> Alignment:
    """The design's alignment, in the same form the LandXML reader gives (ADR 0015 decision 1)."""
    return evaluate_full(design).alignment


def reevaluate(previous: Evaluation, design: AlignmentDesign) -> Evaluation:
    """Evaluate `design` by rebuilding only the PIs near those that changed since `previous.design`.

    Gives the same alignment as `evaluate_full(design)`, element for element. Raises `Infeasible` as
    `evaluate_full` does.
    """
    old_pis = previous.design.pis
    if len(old_pis) == len(design.pis):
        changed = [k for k, (a, b) in enumerate(zip(old_pis, design.pis, strict=True)) if a != b]
    else:
        changed = None
    horizontal = _build_horizontal(design, previous.horizontal, changed)
    return _finish(design, horizontal)


def curve_stations(ev: Evaluation, k: int) -> tuple[float, float]:
    """(TS, ST) stations of the curve at PI `k` in a feasible evaluation."""
    h = ev.horizontal
    unit = h.units[k]
    first = h.offsets[k] + unit.pre_count
    last = first + unit.entry + unit.arc + unit.exit
    assert h.horizontal is not None
    return float(h.horizontal.stations[first]), float(h.horizontal.stations[last])


def _vertex_station(ev: Evaluation, k: int) -> float:
    """The station an edit to PI `k` is anchored at: its TS when it has a curve, else its vertex."""
    unit = ev.horizontal.units[k]
    if unit.entry + unit.arc + unit.exit > 0:
        return curve_stations(ev, k)[0]
    assert ev.horizontal.horizontal is not None
    return float(ev.horizontal.horizontal.stations[ev.horizontal.offsets[k + 1]])


def _empty_span(design: AlignmentDesign, ev: Evaluation, k: int) -> EditSpan:
    s = _vertex_station(ev, k)
    return EditSpan(design.id, (s, s), (s, s), 0.0)


def _unit_range(h: _Horizontal, k: int) -> tuple[float, float]:
    """The stations a unit occupies in its changed form: its curve's TS and ST, or the straight's ends."""
    hz = h.horizontal
    assert hz is not None
    unit = h.units[k]
    base = h.offsets[k]
    if unit.entry + unit.arc + unit.exit > 0:
        ts = base + unit.pre_count
        st = ts + unit.entry + unit.arc + unit.exit
        return float(hz.stations[ts]), float(hz.stations[st])
    return float(hz.stations[base]), float(hz.stations[base + len(unit.segments)])


def _changed_ranges(old_h: _Horizontal, new_h: _Horizontal) -> tuple[range, range]:
    """The unit indices that differ, from the first differing unit to the last, in the old and new designs."""
    mo, mn = len(old_h.units), len(new_h.units)
    common = min(mo, mn)
    p = 1
    while p < common and old_h.units[p].segments == new_h.units[p].segments:
        p += 1
    q = 0
    while q < common - p and old_h.units[mo - 1 - q].segments == new_h.units[mn - 1 - q].segments:
        q += 1
    return range(p, mo - q), range(p, mn - q)


def _moved(s: float, a: float, b: float, delta: float) -> float:
    """Where an anchor at station `s` goes: unchanged up to `a`; inside (a, b] it maps proportionally onto
    (a, b + delta], which keeps the order and meets the shifted tail at b; beyond b it shifts by delta."""
    if s <= a:
        return s
    if s <= b:
        return a + (s - a) * (b + delta - a) / (b - a)
    return s + delta


def _extend_to_ends(
    lo: float,
    hi: float,
    first: tuple[float, float] | None,
    last: tuple[float, float] | None,
    s0: float,
    s1: float,
) -> tuple[float, float]:
    """The ends rule (ADR 0015 §6), shared by vertical and horizontal edits. The profile extrapolates its
    first grade back from VPI 0 and its last grade forward from the last VPI. `first` and `last` are the
    (old, new) stations of VPI 0 and of the last VPI when that grade changes, else None. When VPI 0 lies
    after the start in either state, the span runs from the start; when the last VPI lies before the end,
    it runs to the end."""
    if first is not None and max(first) > s0:
        lo = s0
    if last is not None and min(last) < s1:
        hi = s1
    return lo, hi


def _profile_extent(
    old_stations: list[float],
    old_halves: np.ndarray,
    new_halves: np.ndarray,
    a: float,
    b: float,
    s0: float,
    s1: float,
) -> tuple[float, float]:
    """The old-station extent the profile changes over. The VPI before `a` reaches out to its curve's start,
    and the VPI after `b` to its curve's end, on the larger of its old and new half-lengths. The end rule then
    applies to the end VPIs it reaches: the first grade and the last grade change with them."""
    lo, hi = a, b
    before = [i for i, s in enumerate(old_stations) if s <= a]
    after = [i for i, s in enumerate(old_stations) if s > b]
    if before:
        p = before[-1]
        lo = min(lo, old_stations[p] - max(old_halves[p], new_halves[p]))
    if after:
        q = after[0]
        hi = max(hi, old_stations[q] + max(old_halves[q], new_halves[q]))
    first = (old_stations[0], old_stations[0]) if before and before[-1] == 0 else None
    last = (old_stations[-1], old_stations[-1]) if after and after[0] == len(old_stations) - 1 else None
    return _extend_to_ends(lo, hi, first, last, s0, s1)


def _first_straight(h: _Horizontal) -> Line | None:
    """The straight from the alignment start to the first curve, or None when there is none."""
    if len(h.units) < 2 or not h.units[1].pre_count:
        return None
    return h.units[1].segments[0]


def _first_straight_turned(old_h: _Horizontal, new_h: _Horizontal, at_pi: int, count_changed: bool) -> bool:
    """Whether the first straight turns: its start or its heading changes (ADR 0015 §6). Inserting or
    deleting a PI at index 1 turns it; at any later index the first straight is untouched."""
    if count_changed:
        return at_pi <= 1
    old_first, new_first = _first_straight(old_h), _first_straight(new_h)
    if old_first is None or new_first is None:
        return old_first is not new_first
    return (old_first.start_x, old_first.start_y, old_first.heading_start) != (
        new_first.start_x,
        new_first.start_y,
        new_first.heading_start,
    )


def apply_horizontal(
    design: AlignmentDesign,
    pis: tuple[PI, ...],
    cant: tuple[CurveCant, ...],
    base: Evaluation | None = None,
    at_pi: int = 0,
) -> EditResult:
    """A horizontal edit: new PIs and cant settings, from the committed `base` when given.

    The changed span is the curves that changed, from the old and new stations (ADR 0015 §6), widened to the
    profile it touches. Anchors inside the changed range map proportionally, anchors beyond shift by Δ, and
    the span is the widened range before and after. Raises `Infeasible` when the result cannot be built."""
    old = base if base is not None else evaluate_full(design)
    trial = replace(design, pis=tuple(pis), cant=tuple(cant))
    if trial == design:
        return EditResult(design, _empty_span(design, old, at_pi), old)
    changed = (
        [k for k, (a, b) in enumerate(zip(design.pis, trial.pis, strict=True)) if a != b]
        if len(design.pis) == len(trial.pis)
        else None
    )
    new_h = _build_horizontal(trial, old.horizontal, changed)
    if new_h.issues:
        raise Infeasible(new_h.issues)
    new_windows, cissues = _cant_windows(trial, new_h)
    if cissues:
        raise Infeasible(cissues)
    old_h = old.horizontal
    assert old_h.horizontal is not None and new_h.horizontal is not None
    delta = float(new_h.horizontal.length - old_h.horizontal.length)

    range_old, range_new = _changed_ranges(old_h, new_h)
    old_points = [_unit_range(old_h, k) for k in range_old]
    new_points = [_unit_range(new_h, k) for k in range_new]
    old_cant = {c.pi_index: c for c in design.cant}
    new_cant = {c.pi_index: c for c in trial.cant}
    cant_pis = {k for k in set(old_cant) | set(new_cant) if old_cant.get(k) != new_cant.get(k)}
    old_shapes = _ramp_shapes(old_h, old.design.cant)
    new_shapes = _ramp_shapes(new_h, trial.cant)
    shape_pis = {k for k in set(old_shapes) | set(new_shapes) if old_shapes.get(k) != new_shapes.get(k)}
    # A PI whose unit changed moves its cant ramps, even when its cant setting is the same and its explicit
    # ramps are longer than its transitions; so does a PI whose default ramp shape changed (a kind change).
    window_pis = cant_pis | set(range_old) | set(range_new) | shape_pis
    old_points += [(w[2], w[5]) for w in old.cant_windows if w[0] in window_pis]
    new_points += [(w[2], w[5]) for w in new_windows if w[0] in window_pis]
    if not old_points and not new_points:
        final = trial
        evaluation = _finish(final, new_h)
        return EditResult(final, _empty_span(final, evaluation, at_pi), evaluation)
    if not old_points:
        p = min(range_old.start, len(old_h.offsets) - 1)
        s = float(old_h.horizontal.stations[old_h.offsets[p]])
        old_points = [(s, s)]
    a = min(x for x, _ in old_points)
    b = max(y for _, y in old_points)
    if _first_straight_turned(old_h, new_h, at_pi, len(design.pis) != len(trial.pis)):
        a = min(a, old.alignment.station_start)

    stations = [v.station for v in design.vpis]
    mapped_vpis = tuple(replace(v, station=_moved(v.station, a, b, delta)) for v in design.vpis)
    mapped_breaks = tuple(replace(c, station=_moved(c.station, a, b, delta)) for c in design.chainage_breaks)
    final = replace(trial, vpis=mapped_vpis, chainage_breaks=mapped_breaks)
    evaluation = _finish(final, new_h)

    inside = any(a < s <= b for s in stations)
    lo, hi = a, b
    if inside or delta != 0.0:
        old_halves = old.alignment.vertical.curve_half_lengths()
        new_halves = evaluation.alignment.vertical.curve_half_lengths()
        lo, hi = _profile_extent(
            stations,
            old_halves,
            new_halves,
            a,
            b,
            old.alignment.station_start,
            old.alignment.station_end,
        )
    lo = max(lo, old.alignment.station_start)
    hi = min(hi, old.alignment.station_end)
    return EditResult(final, EditSpan(design.id, (lo, hi), (lo, hi + delta), delta), evaluation)


def apply_vertical(
    design: AlignmentDesign,
    vpis: tuple[VPI, ...],
    index: int,
    base: Evaluation | None = None,
) -> EditResult:
    """A vertical edit of VPI `index`. The span runs from the previous VPI's curve start to the next VPI's
    curve end (ADR 0015 §6). The horizontal is unchanged, so the base's horizontal is reused."""
    old = base if base is not None else evaluate_full(design)
    trial = replace(design, vpis=tuple(vpis))
    if trial == design:
        s = design.vpis[index].station
        return EditResult(design, EditSpan(design.id, (s, s), (s, s), 0.0), old)
    evaluation = _finish(trial, old.horizontal)
    old_halves = old.alignment.vertical.curve_half_lengths()
    new_halves = evaluation.alignment.vertical.curve_half_lengths()
    old_st = [v.station for v in design.vpis]
    new_st = [v.station for v in trial.vpis]
    n = len(old_st)
    left = index - 1 if index > 0 else index
    right = index + 1 if index < n - 1 else index
    lo = old_st[left] - max(old_halves[left], new_halves[left])
    hi = old_st[right] + max(old_halves[right], new_halves[right])
    lo = min(lo, old_st[index], new_st[index])
    hi = max(hi, old_st[index], new_st[index])
    first = (old_st[0], new_st[0]) if index <= 1 else None
    last = (old_st[-1], new_st[-1]) if index >= n - 2 else None
    lo, hi = _extend_to_ends(lo, hi, first, last, old.alignment.station_start, old.alignment.station_end)
    lo = max(lo, old.alignment.station_start)
    hi = min(hi, old.alignment.station_end)
    return EditResult(trial, EditSpan(design.id, (lo, hi), (lo, hi), 0.0), evaluation)


def apply_vertical_count(
    design: AlignmentDesign,
    vpis: tuple[VPI, ...],
    left: int,
    right: int,
    base: Evaluation | None = None,
) -> EditResult:
    """A VPI inserted or deleted between VPI `left` and VPI `right` (old indices; both kept). The grades
    between them change, and with them the curves at both, so the span runs from `left`'s curve start to
    `right`'s curve end, each on the wider of its old and new half-length; the ends rule applies when `left`
    is the first VPI or `right` the last (ADR 0015 §6). The horizontal is unchanged."""
    old = base if base is not None else evaluate_full(design)
    trial = replace(design, vpis=tuple(vpis))
    evaluation = _finish(trial, old.horizontal)
    old_halves = old.alignment.vertical.curve_half_lengths()
    new_halves = evaluation.alignment.vertical.curve_half_lengths()
    old_st = [v.station for v in design.vpis]
    n = len(old_st)
    right_new = right + (len(trial.vpis) - n)
    lo = old_st[left] - max(old_halves[left], new_halves[left])
    hi = old_st[right] + max(old_halves[right], new_halves[right_new])
    first = (old_st[0], old_st[0]) if left == 0 else None
    last = (old_st[-1], old_st[-1]) if right == n - 1 else None
    lo, hi = _extend_to_ends(lo, hi, first, last, old.alignment.station_start, old.alignment.station_end)
    lo = max(lo, old.alignment.station_start)
    hi = min(hi, old.alignment.station_end)
    return EditResult(trial, EditSpan(design.id, (lo, hi), (lo, hi), 0.0), evaluation)


def apply_vertical_radius(
    design: AlignmentDesign,
    vpis: tuple[VPI, ...],
    index: int,
    base: Evaluation | None = None,
) -> EditResult:
    """A vertical-radius change at VPI `index`. Only that VPI's curve changes, since the grades are unchanged,
    so the span is the curve's extent: its half-length on the wider of its old and new curve, either side of
    the VPI (ADR 0015 §6)."""
    old = base if base is not None else evaluate_full(design)
    trial = replace(design, vpis=tuple(vpis))
    station = design.vpis[index].station
    if trial == design:
        return EditResult(design, EditSpan(design.id, (station, station), (station, station), 0.0), old)
    evaluation = _finish(trial, old.horizontal)
    half = max(
        float(old.alignment.vertical.curve_half_lengths()[index]),
        float(evaluation.alignment.vertical.curve_half_lengths()[index]),
    )
    lo = max(station - half, old.alignment.station_start)
    hi = min(station + half, old.alignment.station_end)
    return EditResult(trial, EditSpan(design.id, (lo, hi), (lo, hi), 0.0), evaluation)


def apply_cant(
    design: AlignmentDesign,
    cant: tuple[CurveCant, ...],
    pi_index: int,
    base: Evaluation | None = None,
) -> EditResult:
    """A cant edit at PI `pi_index`. The span covers its cant ramps before and after; the geometry is
    unchanged, so the base's horizontal is reused."""
    old = base if base is not None else evaluate_full(design)
    trial = replace(design, cant=tuple(cant))
    if trial == design:
        return EditResult(design, _empty_span(design, old, pi_index), old)
    evaluation = _finish(trial, old.horizontal)
    stations: list[float] = []
    for ev in (old, evaluation):
        for k, _, start_in, _, _, end_out in ev.cant_windows:
            if k == pi_index:
                stations.extend((start_in, end_out))
    if not stations:
        stations.extend(curve_stations(old, pi_index))
    lo = max(min(stations), old.alignment.station_start)
    hi = min(max(stations), old.alignment.station_end)
    return EditResult(trial, EditSpan(design.id, (lo, hi), (lo, hi), 0.0), evaluation)


def _equal_items(a: object, b: object) -> bool:
    return a == b


def _diff_range(
    old: Sequence[object],
    new: Sequence[object],
    same_suffix: Callable[[object, object], bool] = _equal_items,
) -> tuple[range, range]:
    """The items that differ between two lists, from the first difference to the last, in each (the element
    lists of ADR 0015 §6): the common prefix holds items equal by value, and the common suffix holds items
    that `same_suffix` accepts (equal by value by default)."""
    mo, mn = len(old), len(new)
    common = min(mo, mn)
    p = 0
    while p < common and old[p] == new[p]:
        p += 1
    q = 0
    while q < common - p and same_suffix(old[mo - 1 - q], new[mn - 1 - q]):
        q += 1
    return range(p, mo - q), range(p, mn - q)


def _same_vpi_shifted(a: VPI, b: VPI, delta: float) -> bool:
    """Whether a VPI beyond a span is the same after it: its station moved by the span's change in length, and
    its height, radius and kind did not change (apply_vertical keeps those anchors, ADR 0015 §6)."""
    return (
        abs((b.station - a.station) - delta) <= 1e-6
        and a.height == b.height
        and a.radius == b.radius
        and a.kind == b.kind
    )


def _window_points(ev: Evaluation, other: Evaluation) -> list[tuple[float, float]]:
    """The cant windows of `ev` that `other` does not hold, as station ranges."""
    held = {w[1:] for w in other.cant_windows}
    return [(w[2], w[5]) for w in ev.cant_windows if w[1:] not in held]


def _vpi_span(ev: Evaluation, changed: range) -> tuple[float, float]:
    """The profile span of a changed VPI range in `ev`: from the curve start of the VPI before it to the curve
    end of the VPI after it (apply_vertical's rule), and the ends rule when the range reaches the first or the
    last VPI."""
    vpis = ev.design.vpis
    stations = [v.station for v in vpis]
    halves = ev.alignment.vertical.curve_half_lengths()
    n = len(stations)
    left = max(changed.start - 1, 0)
    right = min(changed.stop, n - 1)
    lo = stations[left] - float(halves[left])
    hi = stations[right] + float(halves[right])
    inside = [stations[i] for i in changed]
    if inside:
        lo, hi = min(lo, *inside), max(hi, *inside)
    first = (stations[0], stations[0]) if changed.start <= 1 else None
    last = (stations[-1], stations[-1]) if changed.stop >= n - 1 else None
    s0, s1 = ev.alignment.station_start, ev.alignment.station_end
    return _extend_to_ends(lo, hi, first, last, s0, s1)


def _side_span(
    ev: Evaluation,
    other: Evaluation,
    points: list[tuple[float, float]],
    turned: bool,
    changed_vpis: range,
    delta: float,
) -> tuple[float, float] | None:
    """One side of a variant span: the horizontal extent of its changed points, widened to the profile it
    touches (`_profile_extent`, index-paired with `other` when both hold the same number of VPIs), and joined
    to the profile span of its changed VPIs."""
    s0, s1 = ev.alignment.station_start, ev.alignment.station_end
    lo_hi: tuple[float, float] | None = None
    if points:
        a = min(x for x, _ in points)
        b = max(y for _, y in points)
        if turned:
            a = min(a, s0)
        lo, hi = a, b
        stations = [v.station for v in ev.design.vpis]
        same_count = len(ev.design.vpis) == len(other.design.vpis)
        inside = any(a < s <= b for s in stations)
        if same_count and (inside or delta != 0.0):
            lo, hi = _profile_extent(
                stations,
                ev.alignment.vertical.curve_half_lengths(),
                other.alignment.vertical.curve_half_lengths(),
                a,
                b,
                s0,
                s1,
            )
        lo_hi = (lo, hi)
    if changed_vpis and ev.design.vpis:
        vlo, vhi = _vpi_span(ev, changed_vpis)
        lo_hi = (vlo, vhi) if lo_hi is None else (min(lo_hi[0], vlo), max(lo_hi[1], vhi))
    if lo_hi is None:
        return None
    return max(lo_hi[0], s0), min(lo_hi[1], s1)


def variant_span(old: Evaluation, new: Evaluation) -> EditSpan | None:
    """The span where two evaluated designs of one alignment differ, for two designs that share no edit
    history (T-206, ADR 0015 §6). It is the span rule of an edit, `apply_horizontal` and `apply_vertical`,
    applied to the two designs' element lists: the units and cant windows that differ, the VPIs that differ,
    and the profile they touch. `before` is the span in `old` and `after` the span in `new`; `delta` is the
    change in length. None when the two designs have the same geometry, profile and cant."""
    old_h, new_h = old.horizontal, new.horizontal
    assert old_h.horizontal is not None and new_h.horizontal is not None
    delta = float(new_h.horizontal.length - old_h.horizontal.length)
    range_old, range_new = _changed_ranges(old_h, new_h)
    old_points = [_unit_range(old_h, k) for k in range_old] + _window_points(old, new)
    new_points = [_unit_range(new_h, k) for k in range_new] + _window_points(new, old)
    changed_old, changed_new = _diff_range(
        old.design.vpis, new.design.vpis, lambda a, b: _same_vpi_shifted(a, b, delta)
    )
    if not old_points and not new_points and not changed_old and not changed_new and delta == 0.0:
        return None
    at_pi = next(
        (k for k, (a, b) in enumerate(zip(old.design.pis, new.design.pis, strict=False)) if a != b),
        min(len(old.design.pis), len(new.design.pis)),
    )
    turned = _first_straight_turned(old_h, new_h, at_pi, len(old.design.pis) != len(new.design.pis))
    before = _side_span(old, new, old_points, turned, changed_old, delta)
    after = _side_span(new, old, new_points, turned, changed_new, delta)
    if before is None or after is None:
        return None
    return EditSpan(new.design.id, before, after, delta)

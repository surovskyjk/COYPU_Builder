"""Following a track through an edit (ADR 0022 §6, ADR 0015 §6).

An edit of an alignment reports its changed span: `(a, b)` before the edit, and Δ, the change in length.
A station up to `a` stays; a station inside `(a, b]` maps in proportion onto `(a, b + Δ]`, which keeps the
order and meets the shifted tail at `b`; a station beyond `b` moves by Δ. Every LRS anchor on the edited
alignment, and the station range of every array over it, is remapped by this rule in the same command. A
world anchor, or an anchor on another alignment, is never touched. A station that falls outside the new
alignment is kept as it is remapped and flagged (`errors.STATION_OUTSIDE`).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from coypu_design.placement.generators import ArraySpec, Spec
from coypu_model.anchor import LrsAnchor, Placement


@dataclass(frozen=True)
class Span:
    """The changed span of one alignment: `before` = (a, b) and Δ (`EditSpan` of ADR 0015)."""

    alignment_id: str
    before: tuple[float, float]
    delta: float


def remap(s: float, span: Span) -> float:
    """Where a station goes through `span`."""
    a, b = span.before
    if s <= a:
        return s
    if s <= b:
        return a + (s - a) * (b + span.delta - a) / (b - a)
    return s + span.delta


def follow_placement(placement: Placement, span: Span) -> Placement:
    """An LRS anchor on the span's alignment, remapped; any other placement as it is."""
    if not isinstance(placement, LrsAnchor) or placement.alignment_id != span.alignment_id:
        return placement
    return replace(placement, s=remap(placement.s, span))


def follow_spec(spec: Spec, span: Span) -> Spec:
    """An array over the span's alignment with its station range remapped; any other spec as it is."""
    if not isinstance(spec, ArraySpec) or spec.alignment != span.alignment_id:
        return spec
    return replace(spec, s_from=remap(spec.s_from, span), s_to=remap(spec.s_to, span))


def outside(s: float, start: float, end: float) -> bool:
    return not (start <= s <= end)

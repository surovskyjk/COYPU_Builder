"""T-205 Part A: the span-local derivation of a parallel track (ADR 0015 section 6 and section 8).

`derive_span_local` re-derives only the derived PIs a reference edit could move, builds the horizontal
from the units the old track had, and projects only the profile stations that moved. It must give the
derived track that `derive_parallel_full` gives of the edited reference: within 1e-9 m in position and
1e-12 in station (acceptance criterion 2), on the Kralupy fixture and on 200 random edits with a fixed
seed, including edits at the ends and edits that add or remove a PI. Its mutant, a span-local derivation
that ignores the margin, is killed by
`test_the_span_local_derivation_reads_the_margin_around_each_changed_pi`."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.alignment import edits
from coypu_design.alignment.alignment_design import PI, Evaluation, Infeasible, TransitionSpec, evaluate_full
from coypu_design.alignment.derive import derive
from coypu_design.alignment.parallel import (
    LEFT,
    RIGHT,
    SpacingRule,
    _common_ends,
    _dirty_range,
    derive_parallel_full,
    derive_span_local,
    regenerate,
)

D = 4.0
RANDOM_EDITS = 200
SEED = 205
POSITION_TOL_M = 1e-9
STATION_TOL_M = 1e-12
PROFILE_STATION_TOL_M = 1e-9
"""A VPI or chainage break keeps its station to this (`parallel.STATION_TOL_M`): the full derivation projects
it with
Newton iterations that carry about 1e-11 m of rounding, which a shift by the change in length does not
reproduce."""
RADIUS_REL_TOL = 1e-9


@pytest.fixture(scope="module")
def kralupy_reference(kralupy):
    return evaluate_full(derive(kralupy.alignment).design)


def _derived(reference: Evaluation, side: int) -> Evaluation:
    result = derive_parallel_full(reference.design, SpacingRule(D), side, reference_evaluation=reference)
    assert not isinstance(result, Infeasible), result
    return result


def _assert_same_track(local, full) -> None:
    """The span-local track equals the full one: the same PIs, cant and VPIs, and the same plan and
    profile."""
    assert len(local.design.pis) == len(full.design.pis)
    for a, b in zip(local.design.pis, full.design.pis, strict=True):
        assert math.hypot(a.e - b.e, a.n - b.n) <= POSITION_TOL_M
        if a.radius is None:
            assert b.radius is None
        else:
            assert a.radius == pytest.approx(b.radius, rel=RADIUS_REL_TOL)
    la, fa = local.alignment, full.alignment
    assert len(la.horizontal.segments) == len(fa.horizontal.segments)
    np.testing.assert_allclose(la.horizontal.stations, fa.horizontal.stations, rtol=0.0, atol=STATION_TOL_M)
    s = np.linspace(la.station_start, la.station_end, 4001)
    gap = np.hypot(*(la.horizontal.point(s) - fa.horizontal.point(s)).T)
    assert float(gap.max()) <= POSITION_TOL_M
    assert len(local.design.vpis) == len(full.design.vpis)
    for a, b in zip(local.design.vpis, full.design.vpis, strict=True):
        assert abs(a.station - b.station) <= PROFILE_STATION_TOL_M
        assert a.height == pytest.approx(b.height, abs=POSITION_TOL_M)
    for a, b in zip(local.design.chainage_breaks, full.design.chainage_breaks, strict=True):
        assert abs(a.station - b.station) <= PROFILE_STATION_TOL_M
    assert [(c.pi_index, c.cant_mm) for c in local.design.cant] == [
        (c.pi_index, c.cant_mm) for c in full.design.cant
    ]


def _check(reference_before: Evaluation, reference_after: Evaluation, derived: Evaluation, side: int):
    rule = SpacingRule(D)
    local = derive_span_local(
        derived,
        reference_before,
        reference_after,
        rule,
        side,
        design_id=derived.design.id,
        name=derived.design.name,
    )
    full = derive_parallel_full(
        reference_after.design,
        rule,
        side,
        reference_evaluation=reference_after,
        design_id=derived.design.id,
        name=derived.design.name,
    )
    if isinstance(full, Infeasible):
        assert isinstance(local, Infeasible)
        return None
    assert not isinstance(local, Infeasible), local
    _assert_same_track(local, full)
    return local


@pytest.mark.parametrize("side", [LEFT, RIGHT], ids=["left", "right"])
def test_kralupy_span_local_derivation_equals_the_full_one_after_each_kind_of_edit(kralupy_reference, side):
    """The fixture: PIs moved in the middle, at each end and by several amounts, and one PI inserted and one
    deleted. An edit the reference refuses is skipped; the number of edits checked is asserted."""
    reference = kralupy_reference
    derived = _derived(reference, side)
    m = len(reference.design.pis)
    moves = [
        (index, de, dn)
        for index in (1, m // 2, m - 2, 0, m - 1)
        for de, dn in ((2.0, 0.0), (-3.5, 1.0), (0.0, -12.0))
    ]
    checked = 0
    for index, de, dn in moves:
        pi = reference.design.pis[index]
        try:
            edit = edits.move_pi(reference.design, index, pi.e + de, pi.n + dn, reference)
        except (Infeasible, edits.LockedEdit):
            continue
        if _check(reference, edit.evaluation, derived, side) is not None:
            checked += 1
    assert checked >= 5, checked
    pis = reference.design.pis
    by_length = sorted(
        range(1, m - 2), key=lambda j: -math.hypot(pis[j + 1].e - pis[j].e, pis[j + 1].n - pis[j].n)
    )
    inserted = _first_feasible(
        lambda j, offset: edits.insert_pi(
            reference.design,
            j + 1,
            PI(
                e=0.5 * (pis[j].e + pis[j + 1].e) + offset,
                n=0.5 * (pis[j].n + pis[j + 1].n),
                radius=None,
                entry=TransitionSpec("none", 0.0),
                exit=TransitionSpec("none", 0.0),
            ),
            reference,
        ),
        [(j, offset) for j in by_length[:6] for offset in (3.0, -3.0, 8.0, -8.0)],
    )
    assert _check(reference, inserted.evaluation, derived, side) is not None
    deleted = _first_feasible(
        lambda index, _shift: edits.delete_pi(reference.design, index, reference),
        [(index, 0.0) for index in range(1, m - 1)],
    )
    assert _check(reference, deleted.evaluation, derived, side) is not None


def _first_feasible(make, options):
    """The first of `options` (index, shift) the reference accepts, as `make(index, shift)` edits it."""
    for index, shift in options:
        try:
            return make(index, shift)
        except (Infeasible, ValueError, edits.LockedEdit):
            continue
    raise AssertionError("no option of the reference edit is feasible")


def _random_edit(rng: np.random.Generator, reference: Evaluation):
    """One random edit of the reference: a PI moved (its ends too), a PI inserted or deleted."""
    design = reference.design
    m = len(design.pis)
    kind = rng.choice(["move", "move", "move", "insert", "delete"])
    if kind == "move":
        index = int(rng.integers(0, m))
        pi = design.pis[index]
        step = rng.uniform(-20.0, 20.0, size=2)
        return edits.move_pi(design, index, pi.e + step[0], pi.n + step[1], reference)
    if kind == "insert":
        index = int(rng.integers(1, m))
        base = design.pis[min(index, m - 1)]
        prev = design.pis[index - 1]
        frac = rng.uniform(0.3, 0.7)
        pi = PI(
            e=prev.e + frac * (base.e - prev.e) + rng.uniform(-15.0, 15.0),
            n=prev.n + frac * (base.n - prev.n) + rng.uniform(-15.0, 15.0),
            radius=None,
            entry=TransitionSpec("none", 0.0),
            exit=TransitionSpec("none", 0.0),
        )
        return edits.insert_pi(design, index, pi, reference)
    index = int(rng.integers(1, m - 1))
    return edits.delete_pi(design, index, reference)


@pytest.mark.parametrize("side", [LEFT, RIGHT], ids=["left", "right"])
def test_200_random_edits_give_the_full_derivation_within_tolerance(kralupy_reference, side):
    """Criterion 2: 200 random edits (fixed seed) of Kralupy that the reference accepts: moves, including the
    ends,
    and insertions and deletions. Each derived track equals `derive_parallel_full`'s, or both refuse it."""
    reference = kralupy_reference
    derived = _derived(reference, side)
    rng = np.random.default_rng(SEED)
    counts = {"move": 0, "insert_or_delete": 0, "refused_by_both": 0}
    attempts = 0
    while sum(counts.values()) < RANDOM_EDITS:
        attempts += 1
        assert attempts <= 20 * RANDOM_EDITS, counts
        before = len(reference.design.pis)
        try:
            edit = _random_edit(rng, reference)
        except (Infeasible, ValueError, edits.LockedEdit):
            continue
        result = _check(reference, edit.evaluation, derived, side)
        if result is None:
            counts["refused_by_both"] += 1
        elif len(edit.evaluation.design.pis) == before:
            counts["move"] += 1
        else:
            counts["insert_or_delete"] += 1
    assert counts["move"] > 0 and counts["insert_or_delete"] > 0, counts


def test_the_span_local_derivation_reads_the_margin_around_each_changed_pi():
    """Mutant: the span-local derivation ignores the margin. The derived PIs that a changed reference PI moves
    are its two neighbours and itself, so a changed PI k dirties k − 1 to k + 1, and a PI added or removed
    dirties
    its neighbours on both sides. A derivation that re-derives only the changed PI gives a different track;
    this
    checks the dirty set itself."""
    assert list(_dirty_range(3, 5, 9, 9)) == [2, 3, 4]
    assert list(_dirty_range(0, 8, 9, 9)) == [0, 1]
    assert list(_dirty_range(7, 1, 9, 9)) == [6, 7, 8]
    assert list(_dirty_range(5, 3, 8, 9)) == [4, 5, 6]
    assert list(_dirty_range(5, 3, 9, 8)) == [4, 5]
    assert list(_dirty_range(8, 0, 8, 8)) == []
    pis = tuple(range(6))
    assert _common_ends(pis, pis) == (6, 0)
    assert _common_ends(pis, pis[:2] + (9,) + pis[3:]) == (2, 3)


def test_regenerate_with_the_old_reference_gives_the_same_track_as_without_it(kralupy_reference):
    """The commit path: `regenerate` with the old reference derives the track span-locally, and its span and Δ
    equal
    those of the whole-reference derivation."""
    reference = kralupy_reference
    derived = _derived(reference, RIGHT)
    pi = reference.design.pis[2]
    edit = edits.move_pi(reference.design, 2, pi.e - 4.0, pi.n, reference)
    rule = SpacingRule(D)
    local = regenerate(derived, edit.evaluation, rule, RIGHT, old_reference=reference)
    whole = regenerate(derived, edit.evaluation, rule, RIGHT)
    assert local is not None and whole is not None and not isinstance(local, Infeasible)
    assert local.span.before == pytest.approx(whole.span.before, abs=1e-9)
    assert local.span.after == pytest.approx(whole.span.after, abs=1e-9)
    assert local.span.delta == pytest.approx(whole.span.delta, abs=1e-9)
    _assert_same_track(local.evaluation, whole.evaluation)

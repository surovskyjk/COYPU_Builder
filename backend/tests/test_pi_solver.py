"""Per-PI horizontal solver: tangent lengths, shift and the transition interface (ADR 0015 decision 2)."""

import math
from decimal import Decimal, getcontext
from math import factorial

import numpy as np
import pytest

from coypu_builder.domain.design import pi_solver
from coypu_builder.domain.geometry.clothoid import Clothoid
from coypu_builder.domain.geometry.cubic_parabola import projected_length_from_arc


def _chain_from_origin(radius, sigma, l1, l2, deflection):
    arc = pi_solver.arc_length(radius, l1, l2, deflection)
    elements, (x, y, h) = pi_solver.curve_chain(
        0.0,
        0.0,
        0.0,
        radius,
        sigma,
        ("clothoid" if l1 > 0 else "none", l1),
        ("clothoid" if l2 > 0 else "none", l2),
        arc,
    )
    return elements, (x, y, h), arc


def _integrated_spiral_end(radius, length, samples=400_001):
    """Position of a clothoid from κ = 0 to κ = 1/R, by direct quadrature of its heading (an oracle that does
    not use the Fresnel integrals the domain uses)."""
    s = np.linspace(0.0, length, samples)
    theta = s * s / (2.0 * radius * length)
    xs = np.trapezoid(np.cos(theta), s)
    ys = np.trapezoid(np.sin(theta), s)
    return float(xs), float(ys)


@pytest.mark.parametrize(
    "radius, length, deflection",
    [
        (300.0, 80.0, 0.5),
        (500.0, 60.0, math.radians(20)),
        (200.0, 80.0, math.radians(120)),
        (800.0, 150.0, 1.4),
    ],
)
def test_classic_shift_matches_the_chain_for_equal_transitions(radius, length, deflection):
    classic = pi_solver.tangent_lengths(radius, length, length, deflection)
    chain = pi_solver.tangent_lengths_chain(radius, length, length, deflection)
    assert classic[0] == pytest.approx(chain[0], abs=1e-9)
    assert classic[1] == pytest.approx(chain[1], abs=1e-9)


@pytest.mark.parametrize("radius, length", [(300.0, 80.0), (1000.0, 40.0), (150.0, 30.0)])
def test_shift_and_offset_match_direct_quadrature_of_the_spiral(radius, length):
    tau = length / (2.0 * radius)
    xs, ys = _integrated_spiral_end(radius, length)
    shift, offset, _ = pi_solver.symmetric_shift(radius, length, 0.5)
    assert shift == pytest.approx(ys - radius * (1.0 - math.cos(tau)), abs=1e-9)
    assert offset == pytest.approx(xs - radius * math.sin(tau), abs=1e-9)


def test_shift_has_the_leading_term_of_the_standard_series():
    # p ≈ L²/(24R) and k ≈ L/2 − L³/(240R²) at leading order; the next terms are O(L⁴/R³) and smaller.
    radius, length = 1000.0, 60.0
    shift, offset, _ = pi_solver.symmetric_shift(radius, length, 0.5)
    assert shift == pytest.approx(length**2 / (24.0 * radius), rel=1e-3)
    assert offset == pytest.approx(length / 2.0 - length**3 / (240.0 * radius**2), abs=1e-7)


def test_classic_tangent_uses_shift_with_the_plus_sign():
    shift, offset, tangent = pi_solver.symmetric_shift(300.0, 80.0, 1.0)
    assert shift > 0.0
    assert tangent == pytest.approx((300.0 + shift) * math.tan(0.5) + offset, abs=1e-12)
    assert tangent == pytest.approx(pi_solver.tangent_lengths_chain(300.0, 80.0, 80.0, 1.0)[0], abs=1e-9)


@pytest.mark.parametrize(
    "radius, l1, l2, deflection",
    [(300.0, 80.0, 40.0, 1.5), (300.0, 40.0, 80.0, 1.5), (400.0, 90.0, 30.0, 0.6), (200.0, 0.0, 60.0, 2.0)],
)
def test_closed_form_tangents_put_the_st_on_the_outgoing_tangent(radius, l1, l2, deflection):
    t1, t2 = pi_solver.tangent_lengths(radius, l1, l2, deflection)
    _, (x, y, h), _ = _chain_from_origin(radius, 1.0, l1, l2, deflection)
    pi_point = np.array([t1, 0.0])
    outgoing = np.array([math.cos(deflection), math.sin(deflection)])
    assert h == pytest.approx(deflection, abs=1e-12)
    assert np.allclose(np.array([x, y]), pi_point + t2 * outgoing, atol=1e-9)


def _integrated_curve_tangents(radius, l1, l2, deflection):
    """(T1, T2) from direct quadrature of the whole curve in its TS frame: entry heading s²/(2R L1), then the
    arc, then the exit heading turning back to D. An oracle that uses neither the closed form nor Fresnel."""
    arc = pi_solver.arc_length(radius, l1, l2, deflection)
    theta_e = l1 / (2.0 * radius)
    theta_x = theta_e + arc / radius
    pieces_s, pieces_theta = [], []
    if l1 > 0:
        s = np.linspace(0.0, l1, 200_001)
        pieces_s.append(s)
        pieces_theta.append(s * s / (2.0 * radius * l1))
    if arc > 0:
        s = np.linspace(0.0, arc, 200_001)
        pieces_s.append(l1 + s)
        pieces_theta.append(theta_e + s / radius)
    if l2 > 0:
        u = np.linspace(0.0, l2, 200_001)
        pieces_s.append(l1 + arc + u)
        pieces_theta.append(theta_x + u / radius - u * u / (2.0 * radius * l2))
    s_all = np.concatenate(pieces_s)
    th_all = np.concatenate(pieces_theta)
    x_end = float(np.trapezoid(np.cos(th_all), s_all))
    y_end = float(np.trapezoid(np.sin(th_all), s_all))
    t2 = y_end / math.sin(deflection)
    t1 = x_end - t2 * math.cos(deflection)
    return t1, t2


@pytest.mark.parametrize("radius, l1, l2, deflection", [(300.0, 80.0, 40.0, 1.5), (250.0, 30.0, 90.0, 0.9)])
def test_closed_form_tangents_match_direct_quadrature_of_the_curve(radius, l1, l2, deflection):
    t1, t2 = pi_solver.tangent_lengths(radius, l1, l2, deflection)
    oracle_t1, oracle_t2 = _integrated_curve_tangents(radius, l1, l2, deflection)
    assert t1 == pytest.approx(oracle_t1, abs=1e-5)
    assert t2 == pytest.approx(oracle_t2, abs=1e-5)
    assert t1 != pytest.approx(t2, abs=1.0)


def test_the_longer_transition_sits_further_from_its_pi():
    t1, t2 = pi_solver.tangent_lengths(300.0, 80.0, 40.0, 1.5)
    assert t1 > t2
    t1b, t2b = pi_solver.tangent_lengths(300.0, 40.0, 80.0, 1.5)
    assert t2b == pytest.approx(t1, abs=1e-9)
    assert t1b == pytest.approx(t2, abs=1e-9)


def test_arc_length_is_radius_times_deflection_less_the_transition_angles():
    radius, l1, l2, deflection = 300.0, 80.0, 40.0, 1.5
    expected = radius * (deflection - l1 / (2 * radius) - l2 / (2 * radius))
    elements, _, arc = _chain_from_origin(radius, 1.0, l1, l2, deflection)
    assert arc == pytest.approx(expected, abs=1e-12)
    arc_element = next(e for e in elements if e.kind == "arc")
    assert arc_element.length == pytest.approx(expected, abs=1e-12)


def test_spiral_element_is_clothoid_with_requested_curvature_ends():
    element = pi_solver.spiral("clothoid", 10.0, 20.0, 0.3, 60.0, 0.0, 1.0 / 300.0)
    assert isinstance(element, Clothoid)
    assert element.curvature_start == 0.0
    assert element.curvature_end == pytest.approx(1.0 / 300.0)
    assert pi_solver.spiral("none", 0.0, 0.0, 0.0, 60.0, 0.0, 0.0) is None
    assert pi_solver.spiral("clothoid", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0) is None


@pytest.mark.parametrize("kind", ["cubic_parabola", "bloss"])
def test_spiral_builds_the_element_of_its_kind(kind):
    element = pi_solver.spiral(kind, 10.0, 20.0, 0.3, 60.0, 0.0, 1.0 / 300.0)
    assert element.kind == kind
    assert element.length == pytest.approx(60.0)
    assert element.start == pytest.approx(np.array([10.0, 20.0]))


def test_a_cubic_parabola_spiral_takes_its_radius_and_side_from_the_curvature():
    entry = pi_solver.spiral("cubic_parabola", 0.0, 0.0, 0.0, 60.0, 0.0, -1.0 / 300.0)
    assert (entry.radius, entry.curvature_sign, entry.is_exit) == pytest.approx((300.0, -1.0, False))
    exit_ = pi_solver.spiral("cubic_parabola", 0.0, 0.0, 0.0, 60.0, 1.0 / 300.0, 0.0)
    assert (exit_.radius, exit_.curvature_sign, exit_.is_exit) == pytest.approx((300.0, 1.0, True))


@pytest.mark.parametrize("k0, k1", [(0.0, 0.0), (1.0 / 300.0, -1.0 / 300.0)])
def test_a_cubic_parabola_needs_exactly_one_end_at_zero_curvature(k0, k1):
    with pytest.raises(ValueError, match="zero curvature"):
        pi_solver.spiral("cubic_parabola", 0.0, 0.0, 0.0, 60.0, k0, k1)


def test_an_unknown_transition_kind_is_refused():
    with pytest.raises(ValueError, match="unknown transition kind"):
        pi_solver.spiral("parabola", 0.0, 0.0, 0.0, 60.0, 0.0, 1.0 / 300.0)


def test_curve_problem_reports_the_radius_need_and_the_negative_arc():
    need = pi_solver.curve_problem("PI 2", 50.0, 200.0, 0.0, math.pi / 2)
    assert need is not None and "needs a radius of at least" in need and "PI 2" in need
    arc = pi_solver.curve_problem("PI 2", 100.0, 200.0, 200.0, math.pi / 2)
    assert arc is not None and "arc would have length" in arc and "PI 2" in arc
    assert pi_solver.curve_problem("PI 2", 300.0, 80.0, 40.0, 1.0) is None


def test_curve_problem_rejects_non_positive_radius_and_no_deflection():
    assert "not a positive radius" in pi_solver.curve_problem("PI 1", 0.0, 0.0, 0.0, 0.5)
    assert "between 0 and 180" in pi_solver.curve_problem("PI 1", 300.0, 0.0, 0.0, 0.0)


def test_deflection_gives_sign_and_magnitude():
    left = pi_solver.deflection(np.array([1.0, 0.0]), np.array([0.0, 1.0]))
    right = pi_solver.deflection(np.array([1.0, 0.0]), np.array([0.0, -1.0]))
    assert left == pytest.approx((1.0, math.pi / 2))
    assert right == pytest.approx((-1.0, math.pi / 2))


def test_the_turn_of_a_transition_comes_from_its_kind_and_unknown_kinds_are_refused():
    assert pi_solver.turn_of("clothoid", 60.0, 400.0) == 60.0 / (2.0 * 400.0)
    assert pi_solver.turn_of("bloss", 60.0, 400.0) == 60.0 / (2.0 * 400.0)
    assert pi_solver.turn_of("none", 0.0, 400.0) == 0.0
    projected = projected_length_from_arc(60.0, 400.0)
    assert pi_solver.turn_of("cubic_parabola", 60.0, 400.0) == pytest.approx(
        math.atan(projected / (2.0 * 400.0)), abs=1e-15
    )
    with pytest.raises(ValueError, match="unknown transition kind"):
        pi_solver.turn_of("parabola", 60.0, 400.0)


def _dsin(x):
    term = total = x
    for n in range(1, 70):
        term = -term * x * x / ((2 * n) * (2 * n + 1))
        total += term
    return total


def _dcos(x):
    term = total = Decimal(1)
    for n in range(1, 70):
        term = -term * x * x / ((2 * n - 1) * (2 * n))
        total += term
    return total


def _reference_tangents(radius, l1, l2, deflection):
    """Tangent lengths in 60-digit arithmetic. Each transition's end point comes from its Fresnel series, the
    shift p and offset k from that, then T1 and T2 from the closed form, independent of Clothoid's floats."""
    getcontext().prec = 60
    big_r = Decimal(radius)
    big_d = Decimal(deflection)

    def shift(length):
        big_l = Decimal(length)
        if big_l == 0:
            return Decimal(0), Decimal(0)
        a = 1 / (2 * big_l * big_r)
        x = sum(
            (-1) ** n * a ** (2 * n) * big_l ** (4 * n + 1) / (factorial(2 * n) * (4 * n + 1))
            for n in range(30)
        )
        y = sum(
            (-1) ** n * a ** (2 * n + 1) * big_l ** (4 * n + 3) / (factorial(2 * n + 1) * (4 * n + 3))
            for n in range(30)
        )
        tau = big_l / (2 * big_r)
        cos_tau = sum((-1) ** n * tau ** (2 * n) / factorial(2 * n) for n in range(30))
        sin_tau = sum((-1) ** n * tau ** (2 * n + 1) / factorial(2 * n + 1) for n in range(30))
        return y - big_r * (1 - cos_tau), x - big_r * sin_tau

    p1, k1 = shift(l1)
    p2, k2 = shift(l2)
    sin_d = _dsin(big_d)
    tan_half = _dsin(big_d / 2) / _dcos(big_d / 2)
    t1 = k1 + (big_r + p1) * tan_half + (p2 - p1) / sin_d
    t2 = k2 + (big_r + p2) * tan_half + (p1 - p2) / sin_d
    getcontext().prec = 28
    return float(t1), float(t2)


@pytest.mark.parametrize("radius", [50.0, 400.0, 3000.0])
@pytest.mark.parametrize("deflection", [1e-7, 1e-6, 1e-4, 0.5, 2.5])
@pytest.mark.parametrize("fractions", [(0.3, 0.1), (0.0, 0.5), (0.9, 0.05), (0.3, 0.3)])
def test_tangent_lengths_match_a_60_digit_reference_within_a_nanometre(radius, deflection, fractions):
    l1 = fractions[0] * 2.0 * radius * deflection
    l2 = fractions[1] * 2.0 * radius * deflection
    t1, t2 = pi_solver.tangent_lengths(radius, l1, l2, deflection)
    r1, r2 = _reference_tangents(radius, l1, l2, deflection)
    assert abs(t1 - r1) <= 1e-9
    assert abs(t2 - r2) <= 1e-9


def test_a_cubic_turn_that_is_not_finite_is_refused_with_a_sentence_not_evaluated():
    problem = pi_solver.curve_problem(
        "PI 1",
        400.0,
        1e200,
        1.0,
        math.radians(175.0),
        entry_kind="cubic_parabola",
        exit_kind="clothoid",
    )
    assert problem is not None and "no finite turn" in problem and "nan" not in problem
    assert pi_solver.cubic_warning("PI 1", "entry", 1e200, 400.0) is None

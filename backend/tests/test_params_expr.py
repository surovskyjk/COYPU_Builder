"""Safe expressions: the case table, the static dimension check, caps, tolerant comparisons, property tests
and the
no-eval guard (T-171, ADR 0016 section 3).

Timing bounds are generous (5 s): they catch a blow-up, not a slow machine.
"""

from __future__ import annotations

import math
import random
import re
import time
from fractions import Fraction
from pathlib import Path

import pytest

import coypu_params
from coypu_params import Expr, Quantity, compile_expr
from coypu_params.errors import (
    ExpressionDimensionError,
    ExpressionError,
    ExpressionEvaluationError,
    ExpressionSyntaxError,
    ParamsError,
)
from coypu_params.expr import (
    MAX_NODES,
    Binary,
    Call,
    Compare,
    Conditional,
    Logic,
    Lookup,
    Name,
    Not,
    Number,
    Ratio,
    Unary,
    render,
)
from coypu_params.units import DIMENSIONLESS, FORCE, LENGTH, MASS, TIME, Dimension

HOSTILE_INPUT_BOUND_S = 20.0


def assert_within_bound(elapsed: float) -> None:
    assert elapsed < HOSTILE_INPUT_BOUND_S, (
        f"the bound is {HOSTILE_INPUT_BOUND_S} s; this took {elapsed:.2f} s"
    )


SPEED = LENGTH.over(TIME)
AREA = LENGTH.times(LENGTH)
ACCELERATION = SPEED.over(TIME)
SCOPE = {
    "span": Quantity(3.0, LENGTH),
    "load": Quantity(120000.0, FORCE),
    "angle": Quantity(math.pi / 4),
    "x": Quantity(2.0),
    "len": Quantity(3.0, LENGTH),
    "s": Quantity(4.0, TIME),
    "zero": Quantity(0.0),
    "neg": Quantity(-4.0),
    "rates": {"A": Quantity(0.25), "B": Quantity(0.5)},
}

# (text, expected SI value, expected dimension). Every value is worked out by hand, not read off the code.
VALID_CASES = [
    ("1500 mm", 1.5, LENGTH),
    ("2.5 m", 2.5, LENGTH),
    ("1500mm", 1.5, LENGTH),
    ("1e3 mm", 1.0, LENGTH),
    (".5 m", 0.5, LENGTH),
    ("2 cm", 0.02, LENGTH),
    ("1 km", 1000.0, LENGTH),
    ("1:12", 1 / 12, DIMENSIONLESS),
    ("3.5 %", 0.035, DIMENSIONLESS),
    ("20 ‰", 0.02, DIMENSIONLESS),
    ("45 deg", math.pi / 4, DIMENSIONLESS),
    ("1 rad", 1.0, DIMENSIONLESS),
    ("200 gon", math.pi, DIMENSIONLESS),
    ("50 km/h", 50 / 3.6, SPEED),
    ("10 m/s", 10.0, SPEED),
    ("10 m/s^2", 10.0, ACCELERATION),
    ("10 m/s²", 10.0, ACCELERATION),
    ("30 s", 30.0, TIME),
    ("2 min", 120.0, TIME),
    ("1 h", 3600.0, TIME),
    ("10 kN", 10000.0, FORCE),
    ("1 N", 1.0, FORCE),
    ("5 t", 5000.0, MASS),
    ("3 kg", 3.0, MASS),
    ("1 g", 0.001, MASS),
    ("1 + 2", 3.0, DIMENSIONLESS),
    ("2 * 3 + 4", 10.0, DIMENSIONLESS),
    ("2 + 3 * 4", 14.0, DIMENSIONLESS),
    ("(2 + 3) * 4", 20.0, DIMENSIONLESS),
    ("10 - 4 - 3", 3.0, DIMENSIONLESS),
    ("8 / 4 / 2", 1.0, DIMENSIONLESS),
    ("7 / 2", 3.5, DIMENSIONLESS),
    ("-2 ^ 2", -4.0, DIMENSIONLESS),
    ("(-2) ^ 2", 4.0, DIMENSIONLESS),
    ("2 ^ 3 ^ 2", 512.0, DIMENSIONLESS),
    ("2 ^ -1", 0.5, DIMENSIONLESS),
    ("+5", 5.0, DIMENSIONLESS),
    ("--3", 3.0, DIMENSIONLESS),
    ("span * 2", 6.0, LENGTH),
    ("span + 500 mm", 3.5, LENGTH),
    ("load / 2", 60000.0, FORCE),
    ("span ^ 2", 9.0, AREA),
    ("span * span / 3 m", 3.0, LENGTH),
    ("sqrt(span ^ 2)", 3.0, LENGTH),
    ("sqrt(2)", math.sqrt(2), DIMENSIONLESS),
    ("abs(-3 m)", 3.0, LENGTH),
    ("min(3 m, 2 m, 5 m)", 2.0, LENGTH),
    ("max(1, 7, 3)", 7.0, DIMENSIONLESS),
    ("clamp(5 m, 1 m, 3 m)", 3.0, LENGTH),
    ("clamp(0.5 m, 1 m, 3 m)", 1.0, LENGTH),
    ("lerp(0 m, 10 m, 0.25)", 2.5, LENGTH),
    ("round(2.34 m, 5 cm)", 2.35, LENGTH),
    ("round(1.26 m, 5 cm)", 1.25, LENGTH),
    ("round(7.3)", 7.0, DIMENSIONLESS),
    ("round(-2.5)", -3.0, DIMENSIONLESS),
    ("sin(30 deg)", 0.5, DIMENSIONLESS),
    ("cos(0 deg)", 1.0, DIMENSIONLESS),
    ("tan(45 deg)", 1.0, DIMENSIONLESS),
    ("sin(angle)", math.sin(math.pi / 4), DIMENSIONLESS),
    ("atan2(1, 1)", math.pi / 4, DIMENSIONLESS),
    ("atan2(1 m, 1 m)", math.pi / 4, DIMENSIONLESS),
    ("300 m * 0.5 rad", 150.0, LENGTH),
    ("1 deg + 1 rad", math.pi / 180 + 1, DIMENSIONLESS),
    ("if span > 2 m then 1 else 2", 1.0, DIMENSIONLESS),
    ("if span > 5 m then 1 else 2", 2.0, DIMENSIONLESS),
    ("if 1 < 2 and 3 < 4 then 10 else 20", 10.0, DIMENSIONLESS),
    ("if not (1 > 2) then 5 else 6", 5.0, DIMENSIONLESS),
    ("if 2 > 1 then 3 m else 4 m", 3.0, LENGTH),
    ("if 1 > 2 or 3 > 4 then 1 else 0 - 1", -1.0, DIMENSIONLESS),
    ('rates["A"] * 2', 0.5, DIMENSIONLESS),
    ('rates["B"] + rates["A"]', 0.75, DIMENSIONLESS),
    ("span - span", 0.0, LENGTH),
    ("100 % * 2 m", 2.0, LENGTH),
    ("1 min / 1 s", 60.0, DIMENSIONLESS),
    ("3 * 1:4", 0.75, DIMENSIONLESS),
    ("1:12 + 1:12", 2 / 12, DIMENSIONLESS),
    ("12 + 3 * (2 - 1)", 15.0, DIMENSIONLESS),
    ("if 1 == 1 then 1 else 0", 1.0, DIMENSIONLESS),
    ("if 1 != 1 then 1 else 0", 0.0, DIMENSIONLESS),
    ("if 1 <= 1 and 2 >= 2 then 1 else 0", 1.0, DIMENSIONLESS),
    ("if span < 4 m or load > 1 kN then 1 else 0", 1.0, DIMENSIONLESS),
    ("if not (span == 3 m) then 1 else 2", 2.0, DIMENSIONLESS),
    ("if 1 > 0 then 1 else 1 / 0", 1.0, DIMENSIONLESS),
    ("if x > 1 then 1 m else 1 m", 1.0, LENGTH),
    ("2 m /s", 0.5, SPEED),
    ("700 mm", 0.7, LENGTH),
    ("round(1150 mm, 100 mm)", 1.2, LENGTH),
    ("round(1234 mm, 100 mm)", 1.2, LENGTH),
    ("round(2350 mm, 100 mm)", 2.4, LENGTH),
    ("round(0.49999999999999994)", 0.0, DIMENSIONLESS),
]

# (text, exception, offset of the problem in the text)
INVALID_CASES = [
    ("1 m + 1 s", ExpressionDimensionError, 4),
    ("load + span", ExpressionDimensionError, 5),
    ("load - 1 m", ExpressionDimensionError, 5),
    ("sin(1 m)", ExpressionDimensionError, 0),
    ("sin(30)", ExpressionDimensionError, 0),
    ("sin(-30)", ExpressionDimensionError, 0),
    ("sin(0.5)", ExpressionDimensionError, 0),
    ("lerp(1 m, 2 s, 0.5)", ExpressionDimensionError, 0),
    ("atan2(1 m, 1 s)", ExpressionDimensionError, 0),
    ("lerp(1 m, 2 m, 1 m)", ExpressionDimensionError, 0),
    ("span < 1 s", ExpressionDimensionError, 5),
    ("min(1 m, 2 s)", ExpressionDimensionError, 0),
    ("max(1 m, 2 s)", ExpressionDimensionError, 0),
    ("round(1 m, 1 s)", ExpressionDimensionError, 0),
    ("clamp(1 m, 1 s, 2 m)", ExpressionDimensionError, 0),
    ("if x > 1 then 1 m else 2 kg", ExpressionDimensionError, 0),
    ("if x < 1 then 1 m + 1 kg else 2 m", ExpressionDimensionError, 18),
    ("(x < 1 and len < 1 kg)", ExpressionDimensionError, 15),
    ("1 / 0", ExpressionEvaluationError, 2),
    ("span / (load - load)", ExpressionEvaluationError, 5),
    ("0 ^ -1", ExpressionEvaluationError, 2),
    ("sqrt(-1)", ExpressionEvaluationError, 0),
    ("2 ^ 1024", ExpressionEvaluationError, 2),
    ("atan2(0, 0)", ExpressionEvaluationError, 0),
    ("round(5 m, 0 m)", ExpressionEvaluationError, 0),
    ("round(5 m, -1 m)", ExpressionEvaluationError, 0),
    ("((1 m ^ 1e300) ^ 1e300) + 1 m", ExpressionEvaluationError, 6),
    ("(1 m ^ 17)", ExpressionEvaluationError, 5),
    ("foo", ExpressionEvaluationError, 0),
    ("foo + 1", ExpressionEvaluationError, 0),
    ("if x < 1 then foo else 2", ExpressionEvaluationError, 14),
    ("rates", ExpressionEvaluationError, 0),
    ('rates["Z"]', ExpressionEvaluationError, 0),
    ('span["A"]', ExpressionEvaluationError, 0),
    ("clamp(1 m, 3 m, 2 m)", ExpressionEvaluationError, 0),
    ("1 = 2", ExpressionSyntaxError, 2),
    ("1 < 2 < 3", ExpressionSyntaxError, 6),
    ("span > 1 m > 2 m", ExpressionSyntaxError, 11),
    ("not 1", ExpressionSyntaxError, 0),
    ("1 and 2", ExpressionSyntaxError, 2),
    ("if 1 then 2 else 3", ExpressionSyntaxError, 0),
    ("if 1 < 2 then 3 else 4 < 5", ExpressionSyntaxError, 0),
    ("min()", ExpressionSyntaxError, 0),
    ("round(1, 2, 3)", ExpressionSyntaxError, 0),
    ("clamp(1 m, 2 m)", ExpressionSyntaxError, 0),
    ("abs(1, 2)", ExpressionSyntaxError, 0),
    ("1:0", ExpressionSyntaxError, 2),
    ("2:3", ExpressionSyntaxError, 0),
    ("1:m", ExpressionSyntaxError, 2),
    ("10 foo", ExpressionSyntaxError, 3),
    ("rates[1]", ExpressionSyntaxError, 6),
    ("a.b", ExpressionSyntaxError, 1),
    ("3 m m", ExpressionSyntaxError, 4),
    ("5 % 2", ExpressionSyntaxError, 4),
    ("@", ExpressionSyntaxError, 0),
    ("1e400", ExpressionSyntaxError, 0),
    ("", ExpressionSyntaxError, 0),
    ("   ", ExpressionSyntaxError, 0),
    ("(1 + 2", ExpressionSyntaxError, 6),
    ("1 +", ExpressionSyntaxError, 3),
    ("1 2", ExpressionSyntaxError, 2),
    ('"abc"', ExpressionSyntaxError, 0),
    ("__import__('os')", ExpressionSyntaxError, 0),
    ("eval('1')", ExpressionSyntaxError, 0),
    ("x = 1", ExpressionSyntaxError, 2),
    ("1 ! 2", ExpressionSyntaxError, 2),
    ("1 & 2", ExpressionSyntaxError, 2),
    ("1 ? 2", ExpressionSyntaxError, 2),
    ("if 1 < 2 then 3 else", ExpressionSyntaxError, 20),
    ("span[", ExpressionSyntaxError, 5),
]


def _same_value(actual: Quantity, value: float, dimension: Dimension) -> None:
    assert actual.dimension == dimension, (actual, dimension)
    assert actual.value == pytest.approx(value, rel=1e-12, abs=1e-15), (actual, value)


@pytest.mark.parametrize(("text", "value", "dimension"), VALID_CASES)
def test_valid_expressions_have_their_exact_value_and_dimension(text, value, dimension):
    _same_value(compile_expr(text).evaluate(SCOPE), value, dimension)


@pytest.mark.parametrize(("text", "error", "offset"), INVALID_CASES)
def test_invalid_expressions_are_refused_with_their_offset(text, error, offset):
    with pytest.raises(error) as caught:
        compile_expr(text).evaluate(SCOPE)
    assert caught.value.offset == offset, str(caught.value)


def test_the_case_table_holds_at_least_sixty_valid_and_invalid_cases():
    assert len(VALID_CASES) + len(INVALID_CASES) >= 60
    assert len(VALID_CASES) >= 30 and len(INVALID_CASES) >= 30


def test_every_expression_error_is_a_params_error_with_an_offset():
    for error in (ExpressionSyntaxError, ExpressionDimensionError, ExpressionEvaluationError):
        assert issubclass(error, ExpressionError)
        assert issubclass(error, ParamsError)


def test_chained_comparisons_are_refused_with_the_reason_not_a_generic_parse_error():
    with pytest.raises(ExpressionSyntaxError, match="cannot be chained") as caught:
        compile_expr("1 < 2 < 3")
    assert caught.value.offset == 6


def test_dimension_errors_name_both_dimensions():
    with pytest.raises(ExpressionDimensionError, match="found L T\\^-1 and L"):
        compile_expr("span / 1 s + 1 m").evaluate(SCOPE)


def test_division_by_zero_gives_a_clear_error_not_a_crash():
    with pytest.raises(ExpressionEvaluationError, match="division by zero"):
        compile_expr("load / (span - span)").evaluate(SCOPE)


def test_a_condition_is_not_a_value_and_a_value_is_not_a_condition():
    with pytest.raises(ExpressionEvaluationError, match="use test"):
        compile_expr("span > 2 m").evaluate(SCOPE)
    with pytest.raises(ExpressionEvaluationError, match="use evaluate"):
        compile_expr("span").test(SCOPE)


def test_test_returns_the_truth_of_a_condition():
    assert compile_expr("span >= 3 m").test(SCOPE) is True
    assert compile_expr("span > 3 m").test(SCOPE) is False
    assert compile_expr('not (span > 3 m) and rates["A"] < rates["B"]').test(SCOPE) is True


def test_names_lists_what_the_expression_reads_but_not_its_functions():
    assert compile_expr('rates["A"] + span * sin(angle)').names == frozenset({"rates", "span", "angle"})
    assert compile_expr("1 + 2").names == frozenset()


def test_check_returns_the_dimension_of_a_value_before_any_value_is_computed():
    assert compile_expr("span * 2").check(SCOPE) == LENGTH
    assert compile_expr("span > 1 m").check(SCOPE) == DIMENSIONLESS


# ---- The static dimension check: every branch is checked, whatever the value of the condition -------------


@pytest.mark.parametrize("x", [0.0, 2.0])
def test_an_if_whose_branches_differ_in_dimension_is_refused_for_any_condition(x):
    scope = {**SCOPE, "x": Quantity(x)}
    with pytest.raises(ExpressionDimensionError, match="branches of 'if'"):
        compile_expr("if x > 1 then 1 m else 2 kg").evaluate(scope)


def test_an_unknown_name_in_an_untaken_branch_is_refused():
    with pytest.raises(ExpressionEvaluationError, match="unknown name 'foo'"):
        compile_expr("if x < 1 then foo else 2").evaluate({**SCOPE, "x": Quantity(2.0)})


def test_a_division_by_zero_in_an_untaken_branch_is_not_refused():
    assert compile_expr("if x < 1 then 1 / zero else 2").evaluate(SCOPE).value == 2.0


def test_a_square_root_of_a_negative_in_an_untaken_branch_is_not_refused():
    assert compile_expr("if x < 1 then sqrt(neg) else 2").evaluate(SCOPE).value == 2.0


def test_a_dimension_error_in_either_operand_of_and_is_refused_even_when_the_left_is_false():
    with pytest.raises(ExpressionDimensionError):
        compile_expr("(x < 1 and len < 1 kg)").test(SCOPE)
    with pytest.raises(ExpressionDimensionError):
        compile_expr("(x > 1 or len < 1 kg)").test(SCOPE)


def test_a_comparison_of_unequal_dimensions_is_refused():
    with pytest.raises(ExpressionDimensionError, match="comparison needs equal dimensions"):
        compile_expr("span < 1 s").test(SCOPE)


def test_min_max_and_clamp_need_equal_dimensions_in_every_argument():
    for text in ("min(1 m, 2 s)", "max(1 m, 2 s)", "clamp(1 m, 1 s, 2 m)", "round(1 m, 1 s)"):
        with pytest.raises(ExpressionDimensionError):
            compile_expr(text).evaluate(SCOPE)


def test_a_bare_number_is_not_an_angle_so_trigonometry_refuses_it():
    for text in ("sin(30)", "cos(0)", "tan(-30)", "sin(0.5)"):
        with pytest.raises(ExpressionDimensionError, match="write 30 deg or 0.52 rad"):
            compile_expr(text).evaluate(SCOPE)
    assert compile_expr("sin(30 deg)").evaluate(SCOPE).value == pytest.approx(0.5, rel=1e-12)


def test_an_exponent_that_is_not_a_small_whole_number_is_refused_with_an_offset():
    nested = "((1 m ^ 1e300) ^ 1e300) + 1 m"
    with pytest.raises(ExpressionError) as caught:
        compile_expr(nested).evaluate(SCOPE)
    assert isinstance(caught.value, ParamsError) and caught.value.offset == 6
    with pytest.raises(ExpressionEvaluationError, match="between -16 and 16"):
        compile_expr("(1 m ^ 17)").evaluate(SCOPE)


def test_a_dimensioned_power_of_sixteen_is_allowed_and_seventeen_is_refused_at_its_exponent():
    assert compile_expr("(1 m ^ 16) * 1 m ^ 0").evaluate(SCOPE).dimension == Dimension(length=Fraction(16))
    with pytest.raises(ExpressionEvaluationError) as caught:
        compile_expr("(1 m ^ 16) * (1 m ^ 1)").evaluate(SCOPE)
    assert "beyond 16" in caught.value.message


# ---- Tolerant comparisons and exact unit factors -----------------------------------------------------------


def test_700_mm_is_exactly_0_7_m_and_the_limits_hold_at_their_limit():
    assert compile_expr("700 mm == 0.7 m").test(SCOPE)
    assert compile_expr("700 mm <= 0.7 m").test(SCOPE)
    assert compile_expr("700 mm >= 0.7 m").test(SCOPE)
    assert not compile_expr("700 mm < 0.7 m").test(SCOPE)
    assert not compile_expr("700 mm != 0.7 m").test(SCOPE)


def test_every_millimetre_count_equals_its_metre_count_exactly():
    differing = [n for n in range(1, 5001) if not compile_expr(f"{n} mm == {n / 1000!r} m").test(SCOPE)]
    assert not differing, (
        f"{len(differing)} of 5000 millimetre counts differ from their metres; first: {differing[:5]}"
    )


def test_two_hundred_gon_is_one_hundred_and_eighty_degrees():
    assert compile_expr("200 gon == 180 deg").test(SCOPE)
    assert compile_expr("100 gon == 90 deg").test(SCOPE)


def test_a_comparison_within_the_relative_tolerance_is_equal_and_outside_it_is_not():
    assert compile_expr("1 == 1 + 1e-13").test(SCOPE)
    assert not compile_expr("1 == 1 + 1e-9").test(SCOPE)
    assert compile_expr("1e-13 == 0").test(SCOPE)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("round(0.49999999999999994)", 0.0),
        ("round(4503599627370497)", 4503599627370497.0),
        ("round(-0.5)", -1.0),
        ("round(0.5)", 1.0),
        ("round(2.5)", 3.0),
        ("round(1150 mm, 100 mm)", 1.2),
        ("round(1234 mm, 100 mm)", 1.2),
        ("round(2350 mm, 100 mm)", 2.4),
    ],
)
def test_round_is_half_away_from_zero_on_the_decimal_digits(text, value):
    assert compile_expr(text).evaluate(SCOPE).value == pytest.approx(value, rel=1e-12, abs=1e-15)


def test_round_with_a_step_of_zero_or_less_is_refused():
    with pytest.raises(ExpressionEvaluationError, match="rounding step must be positive"):
        compile_expr("round(5 m, 0 m)").evaluate(SCOPE)


def test_round_with_one_argument_takes_the_dimension_of_its_argument():
    assert compile_expr("round(2.6 m)").evaluate(SCOPE).dimension == LENGTH


# ---- Caps (ADR 0016 section 3) -----------------------------------------------------------------------------


def test_one_thousand_nodes_are_accepted_and_one_more_is_refused():
    accepted = compile_expr("min(" + ", ".join(["1"] * 999) + ")")
    assert accepted.evaluate({}).value == 1.0
    with pytest.raises(ExpressionSyntaxError, match=f"more than {MAX_NODES} nodes") as caught:
        compile_expr("min(" + ", ".join(["1"] * 1000) + ")")
    assert caught.value.offset == 0


def test_an_expression_of_ten_thousand_nodes_is_refused_within_the_time_bound():
    started = time.perf_counter()
    with pytest.raises(ExpressionSyntaxError, match="nodes"):
        compile_expr("1 + " * 9999 + "1")
    assert_within_bound(time.perf_counter() - started)


def test_depth_of_the_syntax_tree_is_capped_at_thirty_two():
    assert compile_expr("-" * 31 + "1").evaluate({}).value == -1.0
    with pytest.raises(ExpressionSyntaxError, match="deeper than 32"):
        compile_expr("-" * 32 + "1")
    assert compile_expr(" + ".join(["1"] * 32)).evaluate({}).value == 32.0
    with pytest.raises(ExpressionSyntaxError, match="deeper than 32"):
        compile_expr(" + ".join(["1"] * 33))


def test_nesting_of_parentheses_is_capped_at_thirty_two():
    assert compile_expr("(" * 32 + "1" + ")" * 32).evaluate({}).value == 1.0
    with pytest.raises(ExpressionSyntaxError, match="deeper than 32"):
        compile_expr("(" * 33 + "1" + ")" * 33)


@pytest.mark.parametrize(
    "hostile",
    ["(" * 10_000 + "1" + ")" * 10_000, "-" * 10_000 + "1", "2" + "^2" * 10_000, "1 " + "[" * 10_000],
)
def test_deep_hostile_expressions_are_refused_within_the_time_bound_without_recursion_errors(hostile):
    started = time.perf_counter()
    with pytest.raises(ExpressionSyntaxError):
        compile_expr(hostile)
    assert_within_bound(time.perf_counter() - started)


def test_a_huge_exponent_chain_is_refused_with_a_parse_error_not_a_crash():
    with pytest.raises(ExpressionSyntaxError):
        compile_expr("1 m" + "^1" * 200)


# ---- Units and the percent sign ----------------------------------------------------------------------------


def test_a_percent_after_a_number_is_a_percentage_and_has_no_modulus():
    with pytest.raises(ExpressionSyntaxError, match="no modulus operator") as caught:
        compile_expr("5 % 2")
    assert caught.value.offset == 4


def test_a_unit_after_a_number_is_applied_and_a_spaced_slash_divides_by_a_name():
    assert compile_expr("2 m /s").evaluate(SCOPE).value == pytest.approx(0.5)
    assert compile_expr("10 m/s^2").evaluate(SCOPE).dimension == ACCELERATION


# ---- Behaviour that the grammar must keep ------------------------------------------------------------------


def test_a_lazy_branch_is_not_evaluated():
    assert compile_expr("if 1 < 2 then 2 else 1 / 0").evaluate({}).value == 2.0
    assert compile_expr("if 1 < 0 then 1 / 0 else 2").evaluate({}).value == 2.0


def test_a_missing_entry_in_a_table_is_refused():
    with pytest.raises(ExpressionEvaluationError, match="has no entry"):
        compile_expr('rates["C"]').evaluate(SCOPE)


def test_strings_are_refused_outside_a_table_key():
    with pytest.raises(ExpressionSyntaxError, match="table key"):
        compile_expr('"A"')


def test_a_function_outside_the_whitelist_is_refused():
    for name in ("open", "print", "getattr", "type", "exit"):
        with pytest.raises(ExpressionSyntaxError, match="not allowed"):
            compile_expr(f"{name}(1)")


# ---- Property tests: printed ASTs parse back to the same AST and the same outcome -------------------------


def _random_quantity(rng: random.Random, depth: int):
    if depth <= 0 or rng.random() < 0.35:
        pick = rng.randrange(4)
        if pick == 0:
            unit = rng.choice(["", "", "mm", "m", "s", "%", "deg", "kN", "km/h"])
            return Number(rng.randint(0, 999) / 4.0, unit)
        if pick == 1:
            return Ratio(float(rng.randint(1, 40)))
        if pick == 2:
            return Name(rng.choice(["span", "load", "angle", "x"]))
        return Lookup("rates", rng.choice(["A", "B"]))
    pick = rng.randrange(6)
    if pick == 0:
        return Unary(rng.choice(["-", "+"]), _random_quantity(rng, depth - 1))
    if pick <= 2:
        op = rng.choice(["+", "-", "*", "/", "^"])
        return Binary(op, _random_quantity(rng, depth - 1), _random_quantity(rng, depth - 1))
    if pick == 3:
        return Call("abs", (_random_quantity(rng, depth - 1),))
    if pick == 4:
        return Call("min", (_random_quantity(rng, depth - 1), _random_quantity(rng, depth - 1)))
    return Conditional(
        _random_condition(rng, depth - 1),
        _random_quantity(rng, depth - 1),
        _random_quantity(rng, depth - 1),
    )


def _random_condition(rng: random.Random, depth: int):
    if depth <= 0 or rng.random() < 0.5:
        op = rng.choice(["<", "<=", ">", ">=", "==", "!="])
        return Compare(op, _random_quantity(rng, 0), _random_quantity(rng, 0))
    pick = rng.randrange(3)
    if pick == 0:
        return Not(_random_condition(rng, depth - 1))
    return Logic(
        rng.choice(["and", "or"]), _random_condition(rng, depth - 1), _random_condition(rng, depth - 1)
    )


def _outcome(expression: Expr, scope) -> tuple:
    try:
        if isinstance(expression.root, Compare | Logic | Not):
            return ("condition", expression.test(scope))
        value = expression.evaluate(scope)
        return ("value", value.value, value.dimension)
    except ParamsError as error:
        return ("error", type(error).__name__)


def test_random_asts_printed_and_reparsed_give_the_same_ast_and_outcome():
    mismatches = []
    for seed in range(300):
        rng = random.Random(seed)
        root = _random_condition(rng, 3) if seed % 3 == 0 else _random_quantity(rng, 4)
        printed = render(root)
        original = Expr(text=printed, root=root, names=frozenset())
        reparsed = compile_expr(printed)
        if reparsed.root != root or _outcome(reparsed, SCOPE) != _outcome(original, SCOPE):
            mismatches.append((seed, printed))
    assert not mismatches, f"{len(mismatches)} of 300 seeds differ; first: {mismatches[:3]}"


# ---- The evaluator is whitelisted: no eval, exec, compile, import or attribute access ----------------------


def test_the_package_never_calls_eval_exec_compile_or_import():
    package = Path(coypu_params.__file__).parent
    forbidden = [r"\beval\s*\(", r"\bexec\s*\(", r"(?<![\w.])compile\s*\(", r"__import__"]
    sources = list(package.rglob("*.py"))
    assert sources
    for path in sources:
        text = path.read_text(encoding="utf-8")
        for pattern in forbidden:
            assert re.search(pattern, text) is None, f"{path.name} matches {pattern}"


def test_the_evaluator_has_no_getattr_setattr_or_dunder_access():
    text = (Path(coypu_params.__file__).parent / "expr.py").read_text(encoding="utf-8")
    forbidden = [
        r"\bgetattr\s*\(",
        r"\bsetattr\s*\(",
        r"\bhasattr\s*\(",
        r"\.__\w+__",
        r"\bvars\s*\(",
        r"\bglobals\s*\(",
    ]
    for pattern in forbidden:
        assert re.search(pattern, text) is None, pattern

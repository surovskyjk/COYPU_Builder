"""The rule the timing tests judge a budget by (`timing_budget`, T-200): the median within the budget, 90 % of
the samples within 1.5 times it, and `COYPU_TIMING_SCALE` on both."""

from __future__ import annotations

import pytest

from timing_budget import SCALE_VARIABLE, assert_median_within_budget, assert_within_budget, timing_scale

# 20 samples against a 10 ms budget: the median is 9.5 ms, and 18 of them are under 15 ms
SAMPLES = [8.0] * 6 + [9.0] * 4 + [10.0] * 4 + [12.0] * 3 + [14.0] + [20.0, 30.0]


@pytest.fixture(autouse=True)
def unscaled(monkeypatch):
    monkeypatch.delenv(SCALE_VARIABLE, raising=False)


def test_a_median_within_and_nine_samples_in_ten_within_one_and_a_half_times_meet_the_budget():
    assert_within_budget(SAMPLES, 10.0, "op")


def test_a_median_over_the_budget_fails():
    with pytest.raises(AssertionError, match="the median op is 9.50 ms, over 9 ms"):
        assert_within_budget(SAMPLES, 9.0, "op")


def test_a_median_equal_to_the_budget_meets_only_a_budget_stated_as_at_most():
    samples = [9.0, 10.0, 11.0]
    assert_within_budget(samples, 10.0, "op", inclusive=True)
    with pytest.raises(AssertionError, match="median"):
        assert_within_budget(samples, 10.0, "op")


def test_three_samples_in_twenty_over_one_and_a_half_times_the_budget_fail_the_tail():
    samples = [*SAMPLES[:-3], 16.0, 20.0, 30.0]  # the median is unchanged, 17 of 20 are under 15 ms
    with pytest.raises(AssertionError, match="only 17 of 20 samples of op are within 15 ms"):
        assert_within_budget(samples, 10.0, "op")


def test_the_scale_multiplies_the_budget_and_its_tail(monkeypatch):
    monkeypatch.setenv(SCALE_VARIABLE, "0.5")
    with pytest.raises(AssertionError, match="over 5 ms"):
        assert_within_budget(SAMPLES, 10.0, "op")
    with pytest.raises(AssertionError, match="over 5 ms"):
        assert_median_within_budget([9.0, 9.5, 10.0], 10.0, "op")
    monkeypatch.setenv(SCALE_VARIABLE, "2")
    assert timing_scale() == 2.0
    assert_within_budget([16.0] * 18 + [29.0, 31.0], 10.0, "op")  # median 16 < 20, 18 of 20 under 30
    assert_median_within_budget([19.0, 19.5, 30.0], 10.0, "op")


@pytest.mark.parametrize("raw", ["fast", "0", "-1", "nan", "inf"])
def test_a_scale_that_is_not_a_number_above_zero_fails_loudly(monkeypatch, raw):
    monkeypatch.setenv(SCALE_VARIABLE, raw)
    with pytest.raises(ValueError, match=SCALE_VARIABLE):
        assert_within_budget(SAMPLES, 10.0, "op")


def test_an_unset_or_empty_scale_is_one(monkeypatch):
    assert timing_scale() == 1.0
    monkeypatch.setenv(SCALE_VARIABLE, " ")
    assert timing_scale() == 1.0

extends GdUnitTestSuite
## Integration 8: the client's timing rule ([TimingBudget]) is the backend's `tests/timing_budget.py`: `COYPU_TIMING_SCALE` is 1.0 when
## unset or empty, a value that is not a finite number above 0 is refused with its name, and a budget is met by the median, with nine
## samples in ten within 1.5 times it.


func test_an_empty_scale_is_one_and_a_number_above_zero_is_taken() -> void:
	for raw: String in ["", "  "]:
		var parsed := TimingBudget.parse_scale(raw)
		assert_float(float(parsed["scale"])).append_failure_message(raw).is_equal(1.0)
		assert_str(String(parsed["error"])).is_empty()
	var half := TimingBudget.parse_scale(" 0.5 ")
	assert_float(float(half["scale"])).is_equal(0.5)
	assert_str(String(half["error"])).is_empty()
	assert_float(float(TimingBudget.parse_scale("3").get("scale"))).is_equal(3.0)


func test_a_scale_that_is_not_a_finite_number_above_zero_is_refused_with_its_name() -> void:
	for raw: String in ["fast", "1.5x", "0", "-1", "nan", "inf", "-inf"]:
		var parsed := TimingBudget.parse_scale(raw)
		assert_str(String(parsed["error"])).append_failure_message(raw).contains(TimingBudget.SCALE_VARIABLE)
		assert_bool(is_nan(float(parsed["scale"]))).append_failure_message(raw).is_true()


func test_the_median_is_the_middle_sample_or_the_mean_of_the_middle_two() -> void:
	assert_float(TimingBudget.median([5.0, 1.0, 3.0])).is_equal(3.0)
	assert_float(TimingBudget.median([4.0, 1.0, 3.0, 2.0])).is_equal(2.5)
	assert_bool(is_nan(TimingBudget.median([]))).is_true()


func test_a_rate_minimum_is_divided_by_the_scale_so_a_slower_machine_is_asked_for_less() -> void:
	assert_float(TimingBudget.min_rate_at_scale(30.0, 1.0)).is_equal_approx(30.0, 1e-9)
	assert_float(TimingBudget.min_rate_at_scale(30.0, 2.0)).is_equal_approx(15.0, 1e-9)
	assert_float(TimingBudget.min_rate_at_scale(30.0, 0.5)).is_equal_approx(60.0, 1e-9)

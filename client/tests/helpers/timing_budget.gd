class_name TimingBudget
extends RefCounted
## The project's one timing rule in the client tests (integration 8), as the backend's `tests/timing_budget.py` states it. A sample
## measures the operation and any wait for the processor, and on a shared machine a few samples wait. So a budget is met when the median
## sample is within it and at least [constant WITHIN_BUDGET_SHARE] of the samples are within [constant TAIL_FACTOR] times it.
##
## `COYPU_TIMING_SCALE` (an environment variable, a number, 1.0 when unset or empty) multiplies every budget, for a slow or low-clock
## machine. A value that is not a finite number above 0 fails the test that reads it.

const SCALE_VARIABLE := "COYPU_TIMING_SCALE"
const WITHIN_BUDGET_SHARE := 0.9
const TAIL_FACTOR := 1.5


## The scale the text `raw` gives, as `{"scale": float, "error": String}`. The error is empty when the value can be used; otherwise the
## scale is NAN.
static func parse_scale(raw: String) -> Dictionary:
	var text := raw.strip_edges()
	if text.is_empty():
		return {"scale": 1.0, "error": ""}
	if not text.is_valid_float():
		return {"scale": NAN, "error": "%s=%s is not a number" % [SCALE_VARIABLE, raw]}
	var value := text.to_float()
	if is_nan(value) or is_inf(value) or value <= 0.0:
		return {"scale": NAN, "error": "%s=%s must be a finite number above 0" % [SCALE_VARIABLE, raw]}
	return {"scale": value, "error": ""}


## The scale of this run. A value that cannot be used fails `suite` and gives NAN, so every budget scaled by it fails too.
static func scale(suite: GdUnitTestSuite) -> float:
	var parsed := parse_scale(OS.get_environment(SCALE_VARIABLE))
	var error := String(parsed["error"])
	if not error.is_empty():
		suite.fail(error)
	return float(parsed["scale"])


## `budget_ms` scaled by `COYPU_TIMING_SCALE`, for a test that times one sample.
static func scaled(suite: GdUnitTestSuite, budget_ms: float) -> float:
	return budget_ms * scale(suite)


## A rate that must be at least `rate_per_s` (events a second) under `COYPU_TIMING_SCALE`. A rate is the inverse of a time, so a scale
## that multiplies every time budget divides the rate: a machine scaled up for a slower clock is asked for a lower rate. The result
## is NAN when the scale cannot be used (the suite is failed by [method scale]).
static func min_rate(suite: GdUnitTestSuite, rate_per_s: float) -> float:
	return min_rate_at_scale(rate_per_s, scale(suite))


## The minimum rate for a scale already read: `rate_per_s` divided by `scale_value`.
static func min_rate_at_scale(rate_per_s: float, scale_value: float) -> float:
	return rate_per_s / scale_value


## The median of `samples`: the middle one, or the mean of the middle two.
static func median(samples: Array) -> float:
	var sorted := samples.duplicate()
	sorted.sort()
	var n := sorted.size()
	if n == 0:
		return NAN
	return (float(sorted[(n - 1) / 2]) + float(sorted[n / 2])) / 2.0


## The rule: the median of `times_ms` is within `budget_ms`, and at least [constant WITHIN_BUDGET_SHARE] of them are within
## [constant TAIL_FACTOR] times it, both scaled by `COYPU_TIMING_SCALE`. A budget stated as "at most" lets a sample equal its limit
## (`inclusive`). Fails `suite` with the samples when it is not met.
static func assert_within_budget(suite: GdUnitTestSuite, times_ms: Array, budget_ms: float, what: String, inclusive := true) -> void:
	var budget := scaled(suite, budget_ms)
	if is_nan(budget):
		return
	var tail := TAIL_FACTOR * budget
	var middle := median(times_ms)
	var count := times_ms.filter(func(ms: float) -> bool: return _within(ms, tail, inclusive)).size()
	print("budget %s: median %.2f ms of %.1f, %d/%d within %.1f ms" % [what, middle, budget, count, times_ms.size(), tail])
	if times_ms.is_empty():
		suite.fail("no samples of %s" % what)
	elif not _within(middle, budget, inclusive):
		suite.fail("the median %s is %.2f ms, over %.1f ms: %s" % [what, middle, budget, str(times_ms)])
	elif count < WITHIN_BUDGET_SHARE * times_ms.size():
		suite.fail("only %d of %d samples of %s are within %.1f ms: %s" % [count, times_ms.size(), what, tail, str(times_ms)])


static func _within(ms: float, limit: float, inclusive: bool) -> bool:
	return ms <= limit if inclusive else ms < limit

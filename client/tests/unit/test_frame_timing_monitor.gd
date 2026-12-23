extends GdUnitTestSuite
## The frame-timing monitor (T-237, contract 5, acceptance 6): its percentiles equal a nearest-rank reference written here, its counts
## are exact, and its log holds every field the contract names. Samples go in through [method FrameTimingMonitor.record], so the numbers
## are known; one test runs it over real frames to see that it samples them.

const _LOG_DIR := "user://t237_timing"
const _FIELDS: Array[String] = [
	"route", "frames", "frames_over_22_2_ms", "frames_over_budget", "frames_over_budget_by_series", "budgets_ms", "series", "look",
	"eye_size", "refresh_hz", "interface", "version", "started_unix",
]

var _monitor: FrameTimingMonitor


func before_test() -> void:
	_monitor = FrameTimingMonitor.new()
	add_child(_monitor)
	_monitor.set_log_dir(_LOG_DIR)


func after_test() -> void:
	if is_instance_valid(_monitor):
		_monitor.free()
	MockXRInterface.unregister()
	Session.view().set_look(ViewState.ENGINEERING)
	var dir := DirAccess.open(_LOG_DIR)
	if dir != null:
		for file in dir.get_files():
			dir.remove(file)
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_LOG_DIR))


## The reference: the value at rank ceil(p / 100 · n) of the sorted values, counted from 1.
static func _reference(values: Array, p: float) -> float:
	var sorted := values.duplicate()
	sorted.sort()
	var rank := ceili(p * sorted.size() / 100.0)
	return float(sorted[maxi(rank, 1) - 1])


## A spread of frame times with a long tail, in an order that is not sorted.
static func _frame_times() -> Array:
	var values := []
	for i in 137:
		values.append(8.0 + float((i * 37) % 137) * 0.05 + (20.0 if i % 23 == 0 else 0.0))
	return values


func test_nearest_rank_matches_the_reference_on_a_small_set() -> void:
	var values := PackedFloat64Array([50.0, 15.0, 40.0, 35.0, 20.0])
	assert_float(FrameTimingMonitor.nearest_rank(values, 50)).is_equal(35.0)
	assert_float(FrameTimingMonitor.nearest_rank(values, 90)).is_equal(50.0)
	assert_float(FrameTimingMonitor.nearest_rank(values, 99)).is_equal(50.0)
	assert_float(FrameTimingMonitor.nearest_rank(values, 30)).is_equal(20.0)
	assert_float(FrameTimingMonitor.nearest_rank(PackedFloat64Array(), 50)).is_equal(0.0)
	assert_float(FrameTimingMonitor.nearest_rank(PackedFloat64Array([7.0]), 99)).is_equal(7.0)


## Acceptance 6: every series' p50, p90, p99 and max equal the reference.
func test_the_percentiles_of_every_series_equal_the_reference() -> void:
	var values := _frame_times()
	_monitor.start("reference")
	for i in values.size():
		var v: float = values[i]
		_monitor.record({
			"gpu_ms": v, "cpu_render_ms": v * 0.5, "cpu_main_ms": v * 0.25, "frame_ms": v + 1.0, "draw_calls": float(100 + i),
			"primitives": float(1000 * (i % 7)), "video_mem_mb": 512.0 + float(i % 5),
		})
	var report := _monitor.summary()
	var columns := {
		"gpu_ms": values, "cpu_render_ms": values.map(func(v: float) -> float: return v * 0.5),
		"cpu_main_ms": values.map(func(v: float) -> float: return v * 0.25),
		"frame_ms": values.map(func(v: float) -> float: return v + 1.0),
		"draw_calls": range(values.size()).map(func(i: int) -> float: return float(100 + i)),
		"primitives": range(values.size()).map(func(i: int) -> float: return float(1000 * (i % 7))),
		"video_mem_mb": range(values.size()).map(func(i: int) -> float: return 512.0 + float(i % 5)),
	}
	for key: String in columns:
		var stats: Dictionary = report["series"][key]
		for p in [50, 90, 99]:
			assert_float(float(stats["p%d" % p])).override_failure_message("%s p%d" % [key, p]).is_equal(_reference(columns[key], p))
		assert_float(float(stats["max"])).is_equal(float(columns[key].max()))


## Acceptance 6: the frame count, the frames over 22.2 ms and the frames over any budget are counted exactly.
func test_the_counts_are_exact() -> void:
	_monitor.start("counts", {"gpu_ms": 9.0, "cpu_main_ms": 5.0})
	var samples := [
		{"gpu_ms": 8.9, "cpu_main_ms": 4.0, "frame_ms": 11.1},
		{"gpu_ms": 9.0, "cpu_main_ms": 5.0, "frame_ms": 22.2},
		{"gpu_ms": 9.1, "cpu_main_ms": 4.0, "frame_ms": 22.3},
		{"gpu_ms": 7.0, "cpu_main_ms": 5.1, "frame_ms": 30.0},
		{"gpu_ms": 12.0, "cpu_main_ms": 6.0, "frame_ms": 11.0},
	]
	for sample: Dictionary in samples:
		_monitor.record(sample)
	var report := _monitor.summary()
	assert_int(int(report["frames"])).is_equal(5)
	assert_int(int(report["frames_over_22_2_ms"])).is_equal(2)
	assert_int(int(report["frames_over_budget"])).is_equal(3)
	assert_int(int(report["frames_over_budget_by_series"]["gpu_ms"])).is_equal(2)
	assert_int(int(report["frames_over_budget_by_series"]["cpu_main_ms"])).is_equal(2)


## Acceptance 6: [method FrameTimingMonitor.stop] writes the log under `user://xr_timing`-style names, and it holds every field.
func test_stop_writes_a_log_with_every_field() -> void:
	MockXRInterface.register(true)
	Session.view().set_look(ViewState.VR)
	_monitor.start("kralupy cab/run")
	for i in 10:
		_monitor.record({"gpu_ms": 5.0 + i, "frame_ms": 11.1})
	var report := _monitor.stop()
	var path := String(report["path"])
	assert_str(path).starts_with(_LOG_DIR + "/kralupy_cab_run-")
	assert_bool(path.ends_with(".json")).is_true()
	var stamp := path.get_file().trim_prefix("kralupy_cab_run-").trim_suffix(".json")
	assert_int(stamp.length()).is_equal(15)
	assert_bool(stamp.replace("-", "").is_valid_int()).is_true()
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	assert_bool(parsed is Dictionary).is_true()
	var written: Dictionary = parsed
	for field in _FIELDS:
		assert_bool(written.has(field)).override_failure_message("%s missing" % field).is_true()
	for key in FrameTimingMonitor.SERIES:
		for stat in ["p50", "p90", "p99", "max"]:
			assert_bool((written["series"][key] as Dictionary).has(stat)).override_failure_message("%s %s" % [key, stat]).is_true()
	assert_int(int(written["eye_size"][0])).is_equal(2064)
	assert_int(int(written["eye_size"][1])).is_equal(2208)
	assert_float(float(written["refresh_hz"])).is_equal(90.0)
	assert_str(String(written["interface"])).is_equal("Mock")
	assert_str(String(written["look"]["name"])).is_equal("vr")
	assert_int(int(written["look"]["switches"]["msaa"])).is_equal(2)
	assert_bool((written["version"] as Dictionary).has("engine")).is_true()
	assert_bool(_monitor.is_running()).is_false()


func test_the_default_budgets_are_the_apps_9_ms() -> void:
	_monitor.start("defaults")
	var budgets: Dictionary = _monitor.summary()["budgets_ms"]
	assert_float(float(budgets["gpu_ms"])).is_equal(9.0)
	assert_float(float(budgets["cpu_render_ms"])).is_equal(9.0)
	assert_float(float(budgets["cpu_main_ms"])).is_equal(9.0)


## [method FrameTimingMonitor.live] gives the p99 of the last second only.
func test_live_is_the_last_seconds_p99() -> void:
	_monitor.start("live")
	var t0 := 5_000_000
	for i in 50:
		_monitor.record({"gpu_ms": 40.0, "frame_ms": 40.0}, t0 + i * 10_000)
	var t1 := t0 + 2_000_000
	var recent := []
	for i in 90:
		var v := 6.0 + float(i % 10) * 0.1
		recent.append(v)
		_monitor.record({"gpu_ms": v, "frame_ms": v + 5.0}, t1 + i * 11_111)
	var live := _monitor.live()
	assert_float(float(live["gpu_ms"])).is_equal(_reference(recent, 99))
	assert_float(float(live["gpu_ms"])).is_less(40.0)
	assert_bool(live.has("cpu_render_ms") and live.has("cpu_main_ms") and live.has("frame_ms")).is_true()


func test_a_new_start_drops_the_old_samples() -> void:
	_monitor.start("first")
	_monitor.record({"gpu_ms": 1.0})
	_monitor.start("second")
	assert_int(int(_monitor.summary()["frames"])).is_equal(0)
	assert_str(String(_monitor.summary()["route"])).is_equal("second")


## Over real frames the monitor takes one sample a frame (after the first, which has no frame before it).
func test_it_samples_real_frames_while_running() -> void:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(64, 64)
	add_child(viewport)
	_monitor.setup(viewport)
	_monitor.start("frames")
	for i in 6:
		await get_tree().process_frame
	var report := _monitor.summary()
	assert_int(int(report["frames"])).is_between(4, 6)
	assert_float(float(report["series"]["frame_ms"]["max"])).is_greater(0.0)
	_monitor.stop()
	viewport.free()


## A node that holds the main thread for a set time in each `_process`.
class Spinner extends Node:
	var usec := 0


	func _process(_delta: float) -> void:
		var until := Time.get_ticks_usec() + usec
		while Time.get_ticks_usec() < until:
			pass


## `cpu_main_ms` is the frame's own node processing, measured each frame: a node that takes 4 ms makes every sample at least 4 ms.
func test_the_main_thread_time_covers_each_frames_processing() -> void:
	var spinner := Spinner.new()
	spinner.usec = 4000
	add_child(spinner)
	_monitor.start("main thread")
	for i in 8:
		await get_tree().process_frame
	var report := _monitor.summary()
	assert_int(int(report["frames"])).is_greater_equal(5)
	var series: Dictionary = report["series"]["cpu_main_ms"]
	assert_float(float(series["p50"])).is_greater_equal(4.0)
	assert_float(float(series["max"])).is_less(float(report["series"]["frame_ms"]["max"]) + 1.0)
	_monitor.stop()
	spinner.free()


## T-296: the longest frames hold spans that add up to each frame, the context's fields, and the frame's own main-thread time. A context
## the monitor was given is asked with no route running it.
func test_the_longest_frames_have_spans_that_add_up_to_the_frame() -> void:
	var spinner := Spinner.new()
	add_child(spinner)
	_monitor.set_context(func() -> Dictionary: return {"segment": "walk"})
	_monitor.start("long")
	for i in 8:
		spinner.usec = 30000 if i == 4 else 0
		await get_tree().process_frame
	var kept := _monitor.longest()
	_monitor.stop(false)
	spinner.free()
	assert_int(kept.size()).is_greater_equal(5)
	assert_float(kept[0]["process_ms"]).is_greater_equal(30.0)
	assert_float(kept[0]["cpu_main_ms"]).is_greater_equal(30.0)
	for entry in kept:
		assert_str(entry["segment"]).is_equal("walk")
		var total := 0.0
		for span in LongFrames.SPANS:
			total += float(entry[span])
		assert_float(total).is_equal_approx(entry["frame_ms"], 0.05)


## A node that charges a set streaming time to [StreamingClock] in each `_process`.
class Charger extends Node:
	var usec := 0


	func _process(_delta: float) -> void:
		StreamingClock.charge(usec)


## T-240: `streaming_ms` is the streaming time charged in the frame before each sample, so a layer that charges 1.5 ms a frame makes
## the series 1.5 ms (the first frame may read the time before the charges began).
func test_the_streaming_series_is_the_charge_of_the_frame_before() -> void:
	var charger := Charger.new()
	charger.usec = 1500
	add_child(charger)
	_monitor.start("streaming")
	for i in 8:
		await get_tree().process_frame
	var report := _monitor.summary()
	assert_int(int(report["frames"])).is_greater_equal(5)
	var series: Dictionary = report["series"]["streaming_ms"]
	assert_float(float(series["p50"])).is_equal_approx(1.5, 1e-9)
	assert_float(float(series["max"])).is_equal_approx(1.5, 1e-9)
	_monitor.stop(false)
	charger.free()


## T-240: a range's report holds only the samples in it, in the format of the whole; `stop(false)` writes no log.
func test_a_range_reports_only_its_samples_and_stop_without_writing_keeps_no_file() -> void:
	_monitor.start("range")
	for i in 10:
		_monitor.record({"gpu_ms": float(i), "frame_ms": 11.1, "streaming_ms": 0.1 * i})
	assert_int(_monitor.sample_count()).is_equal(10)
	var part := _monitor.summary_range(2, 5)
	assert_int(int(part["frames"])).is_equal(3)
	assert_float(float(part["series"]["gpu_ms"]["p50"])).is_equal(3.0)
	assert_float(float(part["series"]["gpu_ms"]["max"])).is_equal(4.0)
	assert_float(float(part["series"]["streaming_ms"]["max"])).is_equal_approx(0.4, 1e-9)
	for field in _FIELDS:
		assert_bool(part.has(field)).override_failure_message("%s missing" % field).is_true()
	var whole := _monitor.stop(false)
	assert_int(int(whole["frames"])).is_equal(10)
	assert_bool(whole.has("path")).is_false()
	assert_bool(DirAccess.dir_exists_absolute(ProjectSettings.globalize_path(_LOG_DIR))
		and not DirAccess.get_files_at(_LOG_DIR).is_empty()).is_false()

extends GdUnitTestSuite
## [Scenario] parser/validator and the pure statistics in [CaptureDriver] (T-125). No scene tree, no backend,
## no rendering: the capture itself needs a desktop GPU and is exercised by `tools/capture.ps1`.

const _VALID := """
{
  "project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu",
  "resolution": [1280, 720],
  "ready_timeout_s": 45,
  "shots": [
    {"name": "orbit_overview", "camera": "orbit", "time_s": 10.5, "focus_station_m": 9000.0, "settle_frames": 12},
    {"name": "cab_2", "camera": "cab"}
  ],
  "perf": {"camera": "cab", "time_s": 5.0, "rate": 4.0, "duration_s": 10.0}
}
"""


func _shot(fields: String) -> Scenario:
	return Scenario.parse('{"project": "p.coypu", "shots": [%s]}' % fields)


func _assert_error_mentions(scenario: Scenario, fragment: String) -> void:
	var found := false
	for message in scenario.errors():
		if message.contains(fragment):
			found = true
	assert_bool(found).append_failure_message(
		"expected an error containing '%s', got %s" % [fragment, str(scenario.errors())]
	).is_true()
	assert_bool(scenario.is_valid()).is_false()


func test_valid_file_parses_every_field() -> void:
	var scenario := Scenario.parse(_VALID)
	assert_array(scenario.errors()).is_empty()
	assert_bool(scenario.is_valid()).is_true()
	assert_str(scenario.project).is_equal("backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu")
	assert_that(scenario.resolution).is_equal(Vector2i(1280, 720))
	assert_float(scenario.ready_timeout_s).is_equal(45.0)
	assert_int(scenario.shots.size()).is_equal(2)

	var first := scenario.shots[0]
	assert_str(first["name"]).is_equal("orbit_overview")
	assert_str(first["camera"]).is_equal("orbit")
	assert_float(first["time_s"]).is_equal(10.5)
	assert_float(first["focus_station_m"]).is_equal(9000.0)
	assert_int(first["settle_frames"]).is_equal(12)

	assert_bool(scenario.has_perf()).is_true()
	assert_str(scenario.perf["camera"]).is_equal("cab")
	assert_float(scenario.perf["time_s"]).is_equal(5.0)
	assert_float(scenario.perf["rate"]).is_equal(4.0)
	assert_float(scenario.perf["duration_s"]).is_equal(10.0)


func test_defaults_apply_when_optional_fields_are_absent() -> void:
	var scenario := _shot('{"name": "a", "camera": "wayside"}')
	assert_array(scenario.errors()).is_empty()
	assert_that(scenario.resolution).is_equal(Scenario.DEFAULT_RESOLUTION)
	assert_float(scenario.ready_timeout_s).is_equal(Scenario.DEFAULT_READY_TIMEOUT_S)
	assert_int(scenario.shots[0]["settle_frames"]).is_equal(Scenario.DEFAULT_SETTLE_FRAMES)
	assert_bool(scenario.shots[0].has("time_s")).is_false()
	assert_bool(scenario.shots[0].has("focus_station_m")).is_false()
	assert_bool(scenario.has_perf()).is_false()


func test_perf_defaults_time_and_rate() -> void:
	var scenario := Scenario.parse(
		'{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "orbit", "duration_s": 3}}'
	)
	assert_array(scenario.errors()).is_empty()
	assert_float(scenario.perf["time_s"]).is_equal(0.0)
	assert_float(scenario.perf["rate"]).is_equal(Scenario.DEFAULT_PERF_RATE)


func test_invalid_json_is_an_error_not_a_crash() -> void:
	var scenario := Scenario.parse("{ not json")
	_assert_error_mentions(scenario, "not valid JSON")


func test_top_level_must_be_an_object() -> void:
	_assert_error_mentions(Scenario.parse("[1, 2]"), "top level")


func test_empty_text_is_an_error() -> void:
	_assert_error_mentions(Scenario.parse(""), "not valid JSON")


func test_missing_project_and_shots_are_errors() -> void:
	var scenario := Scenario.parse("{}")
	_assert_error_mentions(scenario, "project is required")
	_assert_error_mentions(scenario, "shots is required")


func test_empty_shot_list_is_an_error() -> void:
	_assert_error_mentions(Scenario.parse('{"project": "p", "shots": []}'), "at least one shot")


func test_unknown_camera_is_an_error() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "drone"}'), "unknown camera")


func test_missing_camera_is_an_error() -> void:
	_assert_error_mentions(_shot('{"name": "a"}'), "camera is required")


func test_duplicate_name_is_an_error() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit"}, {"name": "a", "camera": "cab"}')
	_assert_error_mentions(scenario, "duplicate name")


func test_malformed_names_are_errors() -> void:
	for bad_name in ["Upper", "has space", "dash-ed", "", "dot.png", "../escape"]:
		_assert_error_mentions(_shot('{"name": "%s", "camera": "orbit"}' % bad_name), "must match [a-z0-9_]+")
	_assert_error_mentions(_shot('{"name": 7, "camera": "orbit"}'), "must match [a-z0-9_]+")
	_assert_error_mentions(_shot('{"camera": "orbit"}'), "name is required")


func test_negative_values_are_errors() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "time_s": -1}'), "time_s")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "focus_station_m": -5}'), "focus_station_m")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "settle_frames": -1}'), "settle_frames")
	_assert_error_mentions(Scenario.parse('{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "ready_timeout_s": 0}'), "ready_timeout_s")
	_assert_error_mentions(Scenario.parse('{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "resolution": [0, 900]}'), "resolution")


func test_wrong_types_are_errors() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "time_s": "soon"}'), "time_s must be a number")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "time_s": true}'), "time_s must be a number")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "settle_frames": 2.5}'), "whole number")
	_assert_error_mentions(Scenario.parse('{"project": "p", "shots": "none"}'), "shots must be an array")
	_assert_error_mentions(Scenario.parse('{"project": 3, "shots": [{"name": "a", "camera": "orbit"}]}'), "project")
	_assert_error_mentions(Scenario.parse('{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "resolution": [1600]}'), "resolution")


func test_unknown_keys_are_errors_so_typos_do_not_pass_silently() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "settle_frame": 5}'), "unknown key 'settle_frame'")
	_assert_error_mentions(
		Scenario.parse('{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "shot": []}'), "unknown key 'shot'"
	)


func test_orbit_adjustments_parse_and_need_the_orbit_camera() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "orbit_zoom_notches": -3, "orbit_drag_px": [10, -20.5]}')
	assert_array(scenario.errors()).is_empty()
	assert_int(scenario.shots[0]["orbit_zoom_notches"]).is_equal(-3)
	assert_that(scenario.shots[0]["orbit_drag_px"]).is_equal(Vector2(10.0, -20.5))

	_assert_error_mentions(_shot('{"name": "a", "camera": "cab", "orbit_zoom_notches": 2}'), "need the orbit camera")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_drag_px": [1]}'), "orbit_drag_px must be")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_drag_px": ["a", 1]}'), "orbit_drag_px[0]")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_zoom_notches": 1.5}'), "whole number")


func test_every_problem_is_reported_in_one_pass() -> void:
	var scenario := _shot('{"name": "A", "camera": "drone", "time_s": -1}')
	assert_int(scenario.errors().size()).is_greater_equal(3)


func test_perf_errors() -> void:
	var base := '"project": "p", "shots": [{"name": "a", "camera": "orbit"}]'
	_assert_error_mentions(Scenario.parse('{%s, "perf": {"camera": "orbit"}}' % base), "duration_s is required")
	_assert_error_mentions(Scenario.parse('{%s, "perf": {"camera": "orbit", "duration_s": 0}}' % base), "duration_s")
	_assert_error_mentions(Scenario.parse('{%s, "perf": {"camera": "x", "duration_s": 2}}' % base), "unknown camera")
	_assert_error_mentions(Scenario.parse('{%s, "perf": {"camera": "orbit", "duration_s": 2, "rate": 99}}' % base), "rate")
	_assert_error_mentions(Scenario.parse('{%s, "perf": 5}' % base), "perf must be an object")


func test_time_beyond_the_run_is_an_error_once_the_run_is_known() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "time_s": 600}')
	assert_array(scenario.errors()).is_empty()
	scenario.check_against_run(true, 500.0)
	_assert_error_mentions(scenario, "beyond the run's duration")


func test_time_at_exactly_the_duration_is_allowed() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "time_s": 500}')
	assert_int(scenario.check_against_run(true, 500.0).size()).is_equal(0)
	assert_bool(scenario.is_valid()).is_true()


func test_time_or_cab_without_a_run_is_an_error() -> void:
	var timed := _shot('{"name": "a", "camera": "orbit", "time_s": 1}')
	timed.check_against_run(false, 0.0)
	_assert_error_mentions(timed, "needs a run")

	var cab := _shot('{"name": "a", "camera": "cab"}')
	cab.check_against_run(false, 0.0)
	_assert_error_mentions(cab, "cab camera needs a run")


func test_shots_without_time_are_fine_without_a_run() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "focus_station_m": 10}')
	assert_int(scenario.check_against_run(false, 0.0).size()).is_equal(0)


## T-141 fix round: a shot between two stops, and a pointer on the scrub row or a stop marker, need a run. A pointer on the Profile
## tab does not (a click there sets the cursor), and neither does a run that is present.
func test_between_stops_and_a_timeline_pointer_need_a_run() -> void:
	var between := _shot('{"name": "a", "camera": "orbit", "between_stops": 0}')
	between.check_against_run(false, 0.0)
	_assert_error_mentions(between, "between_stops needs a run")

	var scrub := _shot('{"name": "b", "camera": "orbit", "ui": "visible", "pointer": {"scrub_s": 10}}')
	scrub.check_against_run(false, 0.0)
	_assert_error_mentions(scrub, "a pointer on the timeline needs a run")

	var marker := _shot('{"name": "c", "camera": "orbit", "ui": "visible", "pointer": {"stop_index": 0}}')
	marker.check_against_run(false, 0.0)
	_assert_error_mentions(marker, "a pointer on the timeline needs a run")

	var profile := _shot('{"name": "d", "camera": "orbit", "ui": "visible", "bottom_tab": "profile", "pointer": {"profile_fraction": 0.4}}')
	assert_int(profile.check_against_run(false, 0.0).size()).append_failure_message("a Profile pointer needs no run").is_equal(0)

	var with_run := _shot('{"name": "e", "camera": "orbit", "ui": "visible", "between_stops": 0, "pointer": {"scrub_s": 10}}')
	assert_int(with_run.check_against_run(true, 100.0).size()).append_failure_message("a run is present").is_equal(0)


## T-141 fix round: the `pointer` block names exactly one target, and each target's value is checked.
func test_the_pointer_block_names_exactly_one_target_and_checks_its_value() -> void:
	var scrub := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "pointer": {"scrub_s": 600.0}}')
	assert_array(scrub.errors()).is_empty()
	assert_float(float((scrub.shots[0]["pointer"] as Dictionary)["scrub_s"])).is_equal(600.0)

	var index := _shot('{"name": "b", "camera": "orbit", "ui": "visible", "pointer": {"stop_index": 2}}')
	assert_array(index.errors()).is_empty()
	assert_int(int((index.shots[0]["pointer"] as Dictionary)["stop_index"])).is_equal(2)

	var fraction := _shot('{"name": "c", "camera": "orbit", "ui": "visible", "pointer": {"profile_fraction": 0.4}}')
	assert_array(fraction.errors()).is_empty()
	assert_float(float((fraction.shots[0]["pointer"] as Dictionary)["profile_fraction"])).is_equal(0.4)

	var two := _shot('{"name": "d", "camera": "orbit", "ui": "visible", "pointer": {"scrub_s": 1, "stop_index": 0}}')
	_assert_error_mentions(two, "pointer names one of")

	var none := _shot('{"name": "e", "camera": "orbit", "ui": "visible", "pointer": {}}')
	_assert_error_mentions(none, "pointer names one of")

	var negative := _shot('{"name": "f", "camera": "orbit", "ui": "visible", "pointer": {"stop_index": -1}}')
	_assert_error_mentions(negative, "pointer stop_index must not be negative")

	var zero := _shot('{"name": "g", "camera": "orbit", "ui": "visible", "pointer": {"profile_fraction": 0}}')
	_assert_error_mentions(zero, "pointer profile_fraction must be above 0")

	var beyond := _shot('{"name": "h", "camera": "orbit", "ui": "visible", "pointer": {"profile_fraction": 1.5}}')
	_assert_error_mentions(beyond, "pointer profile_fraction must be between 0 and 1")

	var unknown := _shot('{"name": "i", "camera": "orbit", "ui": "visible", "pointer": {"scrub": 1}}')
	_assert_error_mentions(unknown, "unknown key 'scrub'")


## T-141 fix round: the two timeline scenarios are valid. The 1280 by 680 one keeps its five shots; the 1600 by 900 one has the
## Engineering and the Sandbox between-stops shots, so the default size is covered as well as the minimum.
func test_the_timeline_scenarios_cover_the_minimum_and_the_default_size() -> void:
	var small := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/timeline.json"))
	assert_array(small.errors()).is_empty()
	assert_int(small.resolution.x).is_equal(1280)
	assert_int(small.resolution.y).is_equal(680)
	assert_int(small.shots.size()).is_equal(5)

	var large := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/timeline_1600.json"))
	assert_array(large.errors()).is_empty()
	assert_int(large.resolution.x).is_equal(1600)
	assert_int(large.resolution.y).is_equal(900)
	var presets := PackedStringArray()
	for shot in large.shots:
		assert_bool(shot.has("between_stops")).is_true()
		presets.append(String(shot["preset"]))
	assert_array(Array(presets)).is_equal(["engineering", "sandbox"])


func test_perf_running_past_the_end_of_the_run_is_an_error() -> void:
	var scenario := Scenario.parse(_VALID)
	scenario.check_against_run(true, 1000.0)
	assert_bool(scenario.is_valid()).is_true()

	scenario = Scenario.parse(_VALID)
	scenario.check_against_run(true, 30.0)
	_assert_error_mentions(scenario, "perf:")


func test_the_shipped_default_scenario_is_valid_and_covers_the_required_views() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/kralupy_m2.json")
	assert_str(text).is_not_empty()
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).is_empty()
	assert_int(scenario.shots.size()).is_greater_equal(5)
	assert_bool(scenario.has_perf()).is_true()
	var cameras := {}
	for shot in scenario.shots:
		cameras[shot["camera"]] = true
	for camera in Scenario.CAMERAS:
		assert_bool(cameras.has(camera)).append_failure_message("no %s shot" % camera).is_true()
	scenario.check_against_run(true, 1159.0)
	assert_array(scenario.errors()).is_empty()


const _BACKGROUND := Color(0.09, 0.1, 0.12)


func _filled(width: int, height: int, color: Color) -> Image:
	var image := Image.create_empty(width, height, false, Image.FORMAT_RGBA8)
	image.fill(color)
	return image


func _assert_finite(value: float) -> void:
	assert_bool(is_nan(value) or is_inf(value)).append_failure_message("value is NaN or infinite").is_false()


## `Image.fill` quantises the clear colour to 8 bits, exactly as the renderer does (23, 26, 31).
func _frame_problem_of(image: Image) -> String:
	var stats := CaptureDriver.luma_stats(image)
	var fraction := CaptureDriver.scene_fraction(image, _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)
	return Scenario.frame_problem(stats.x, stats.y, fraction)


func test_frame_problem_flags_empty_black_overexposed_and_flat_frames() -> void:
	assert_str(Scenario.frame_problem(0.10, 0.015, 0.0032)).is_empty()
	assert_str(Scenario.frame_problem(0.10, 0.0, 0.0)).contains("empty scene")
	assert_str(Scenario.frame_problem(0.10, 0.04, Scenario.SCENE_FRACTION_MIN / 2.0)).contains("empty scene")
	assert_str(Scenario.frame_problem(0.01, 0.05, 1.0)).contains("black")
	assert_str(Scenario.frame_problem(0.99, 0.05, 1.0)).contains("overexposed")
	assert_str(Scenario.frame_problem(0.40, 0.001, 1.0)).contains("flat")
	assert_str(Scenario.frame_problem(NAN, 0.3, 0.5)).is_not_empty()
	assert_str(Scenario.frame_problem(0.4, NAN, 0.5)).is_not_empty()
	assert_str(Scenario.frame_problem(0.4, 0.3, NAN)).is_not_empty()


func test_an_all_background_image_fails_the_frame_check() -> void:
	var image := _filled(1600, 900, _BACKGROUND)
	assert_float(CaptureDriver.scene_fraction(image, _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)).is_equal(0.0)
	assert_str(_frame_problem_of(image)).contains("empty scene")


func test_an_all_black_image_fails_the_frame_check() -> void:
	var image := _filled(64, 64, Color.BLACK)
	assert_float(CaptureDriver.scene_fraction(image, _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)).is_equal(1.0)
	assert_str(_frame_problem_of(image)).contains("black")


func test_an_all_white_image_fails_the_frame_check() -> void:
	assert_str(_frame_problem_of(_filled(64, 64, Color.WHITE))).contains("overexposed")


func test_a_sparse_thin_line_like_the_orbit_overview_passes_the_frame_check() -> void:
	var image := _filled(1600, 900, _BACKGROUND)
	var track := Color(0.45, 0.42, 0.38)
	for x in 1600:
		var y := 700 - int(x * 0.4)
		for dy in 3:
			image.set_pixel(x, y + dy, track)
	var fraction := CaptureDriver.scene_fraction(image, _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)
	assert_float(fraction).is_between(0.003, 0.004)
	assert_str(_frame_problem_of(image)).is_empty()


func test_scene_fraction_ignores_differences_within_the_tolerance() -> void:
	var near := _BACKGROUND + Color(0.01, -0.01, 0.01, 0.0)
	assert_float(CaptureDriver.scene_fraction(_filled(8, 8, near), _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)).is_equal(0.0)
	var far := _BACKGROUND + Color(0.0, 0.0, 0.1, 0.0)
	assert_float(CaptureDriver.scene_fraction(_filled(8, 8, far), _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)).is_equal(1.0)


func test_scene_fraction_counts_the_share_of_differing_pixels() -> void:
	var image := _filled(8, 8, _BACKGROUND)
	image.fill_rect(Rect2i(0, 0, 2, 8), Color.WHITE)
	assert_float(CaptureDriver.scene_fraction(image, _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)).is_equal(0.25)
	assert_float(CaptureDriver.scene_fraction(Image.new(), _BACKGROUND, Scenario.BACKGROUND_TOLERANCE)).is_equal(0.0)


func test_luma_stats_of_flat_and_split_images() -> void:
	var black_stats := CaptureDriver.luma_stats(_filled(8, 8, Color.BLACK))
	_assert_finite(black_stats.x)
	_assert_finite(black_stats.y)
	assert_float(black_stats.x).is_equal_approx(0.0, 1e-6)
	assert_float(black_stats.y).is_equal_approx(0.0, 1e-6)

	var white_stats := CaptureDriver.luma_stats(_filled(8, 8, Color.WHITE))
	_assert_finite(white_stats.x)
	assert_float(white_stats.x).is_equal_approx(1.0, 1e-3)

	var split := _filled(8, 8, Color.BLACK)
	split.fill_rect(Rect2i(0, 0, 4, 8), Color.WHITE)
	var split_stats := CaptureDriver.luma_stats(split)
	_assert_finite(split_stats.x)
	_assert_finite(split_stats.y)
	assert_float(split_stats.x).is_equal_approx(0.5, 1e-3)
	assert_float(split_stats.y).is_equal_approx(0.5, 1e-3)
	assert_str(Scenario.frame_problem(split_stats.x, split_stats.y, 0.5)).is_empty()


## T-325: a black picture does not pass for one that shows something, whatever little lies at its edge.
func test_the_lit_share_tells_a_black_picture() -> void:
	var black := _filled(200, 100, Color.BLACK)
	assert_float(CaptureDriver.lit_share(black)).is_equal(0.0)
	black.fill_rect(Rect2i(0, 0, 200, 10), Color.WHITE)
	assert_float(CaptureDriver.lit_share(black)).is_less(CaptureDriver.LIT_SHARE)
	assert_float(CaptureDriver.lit_share(null)).is_equal(0.0)
	assert_float(CaptureDriver.lit_share(_filled(200, 100, Color(0.1, 0.12, 0.1)))).is_equal(1.0)
	var half := _filled(200, 100, Color.BLACK)
	half.fill_rect(Rect2i(0, 0, 100, 100), Color.DARK_GREEN)
	assert_float(CaptureDriver.lit_share(half)).is_equal_approx(0.5, 0.02)


func test_luma_stats_of_an_empty_image_is_zero_not_nan() -> void:
	var stats := CaptureDriver.luma_stats(Image.new())
	_assert_finite(stats.x)
	_assert_finite(stats.y)
	assert_that(stats).is_equal(Vector2.ZERO)


func test_luma_stats_weights_green_above_blue() -> void:
	var green := CaptureDriver.luma_stats(_filled(2, 2, Color(0, 1, 0)))
	var blue := CaptureDriver.luma_stats(_filled(2, 2, Color(0, 0, 1)))
	_assert_finite(green.x)
	_assert_finite(blue.x)
	assert_float(green.x).is_equal_approx(0.7152, 1e-3)
	assert_float(blue.x).is_equal_approx(0.0722, 1e-3)


func test_frame_stats_use_nearest_rank_percentiles() -> void:
	var samples := PackedFloat64Array()
	for i in range(1, 101):
		samples.append(float(i))
	var stats := CaptureDriver.frame_stats(samples)
	assert_int(stats["frames"]).is_equal(100)
	assert_float(stats["p50_ms"]).is_equal(50.0)
	assert_float(stats["p95_ms"]).is_equal(95.0)
	assert_float(stats["p99_ms"]).is_equal(99.0)
	assert_float(stats["max_ms"]).is_equal(100.0)
	assert_float(stats["mean_ms"]).is_equal_approx(50.5, 1e-9)
	assert_int(stats["over_16_7_ms"]).is_equal(84)
	assert_int(stats["over_33_3_ms"]).is_equal(67)


func test_frame_stats_of_no_frames_are_zero() -> void:
	var stats := CaptureDriver.frame_stats(PackedFloat64Array())
	assert_int(stats["frames"]).is_equal(0)
	assert_float(stats["max_ms"]).is_equal(0.0)


func test_cli_args_carry_the_capture_flags() -> void:
	var result := CliArgs.parse(
		PackedStringArray(["--project", "p.coypu", "--capture", "s.json", "--capture-out", "/opt/coypu-test-out"])
	)
	assert_str(result.get("capture", "")).is_equal("s.json")
	assert_str(result.get("capture_out", "")).is_equal("/opt/coypu-test-out")
	assert_str(result.get("project", "")).is_equal("p.coypu")


func test_shots_default_to_hidden_ui_and_the_engineering_preset() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit"}')
	assert_array(scenario.errors()).is_empty()
	assert_str(scenario.shots[0]["ui"]).is_equal("hidden")
	assert_str(scenario.shots[0]["preset"]).is_equal("engineering")
	assert_bool(scenario.shots[0].has("panel_opacity")).is_false()
	assert_bool(scenario.shots[0].has("dialog")).is_false()


func test_visible_shots_read_preset_opacity_and_dialog() -> void:
	var scenario := _shot(
		'{"name": "a", "camera": "orbit", "ui": "visible", "preset": "sandbox", "panel_opacity": 0.4, "dialog": "envelope_export"}'
	)
	assert_array(scenario.errors()).is_empty()
	assert_str(scenario.shots[0]["ui"]).is_equal("visible")
	assert_str(scenario.shots[0]["preset"]).is_equal("sandbox")
	assert_float(scenario.shots[0]["panel_opacity"]).is_equal(0.4)
	assert_str(scenario.shots[0]["dialog"]).is_equal("envelope_export")


func test_ui_keys_are_validated() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "sometimes"}'), "ui must be one of")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "preset": "neon"}'), "preset must be one of")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "panel_opacity": 0.1}'), "panel_opacity must be within")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "nope"}'), "dialog must be one of")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "preset": "sandbox"}'), "needs")


func test_perf_block_can_pose_the_ui_and_ask_for_a_baseline() -> void:
	var scenario := Scenario.parse(
		'{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "cab", "duration_s": 3, "ui": "visible", "preset": "sandbox", "panel_opacity": 0.4, "baseline": true}}'
	)
	assert_array(scenario.errors()).is_empty()
	assert_str(scenario.perf["ui"]).is_equal("visible")
	assert_str(scenario.perf["preset"]).is_equal("sandbox")
	assert_float(scenario.perf["panel_opacity"]).is_equal(0.4)
	assert_bool(scenario.perf["baseline"]).is_true()
	assert_bool(Scenario.parse(_VALID).perf["baseline"]).is_false()


func test_overlay_text_and_dialog_offset_are_read() -> void:
	var scenario := _shot(
		'{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "settings", "dialog_offset_px": [-40, 12.5], "overlay_text": "\u010c\u00da"}'
	)
	assert_array(scenario.errors()).is_empty()
	assert_that(scenario.shots[0]["dialog_offset_px"]).is_equal(Vector2(-40.0, 12.5))
	assert_str(scenario.shots[0]["overlay_text"]).is_equal("\u010c\u00da")


func test_overlay_text_and_dialog_offset_are_validated() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "overlay_text": ""}'), "overlay_text")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "dialog_offset_px": [1, 2]}'), "needs a dialog")
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "settings", "dialog_offset_px": [1]}'), "dialog_offset_px"
	)


func test_imports_must_be_a_list_of_dictionaries() -> void:
	var listed := Scenario.parse('{"project": "p.coypu", "imports": [{"kind": "terrain", "path": "a.xml"}], "shots": [{"name": "a", "camera": "orbit"}]}')
	assert_array(listed.errors()).is_empty()
	assert_int(listed.imports.size()).is_equal(1)
	assert_str(String(listed.imports[0]["kind"])).is_equal("terrain")

	var empty := Scenario.parse('{"project": "p.coypu", "imports": [], "shots": [{"name": "a", "camera": "orbit"}]}')
	assert_array(empty.errors()).is_empty()
	assert_bool(empty.imports.is_empty()).is_true()

	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "imports": "a.xml", "shots": [{"name": "a", "camera": "orbit"}]}'),
		"imports must be an array"
	)
	var mixed := Scenario.parse('{"project": "p.coypu", "imports": [{"kind": "terrain"}, "a.xml"], "shots": [{"name": "a", "camera": "orbit"}]}')
	_assert_error_mentions(mixed, "imports[1] must be an object")
	assert_int(mixed.imports.size()).is_equal(1)

	# T-135 Part C: a provider import keeps its provider id and its query for import.inspect and import.run.
	var provider := Scenario.parse('{"project": "p.coypu", "imports": [{"kind": "terrain", "provider": "copernicus-glo30", "query": {"clip": {"type": "corridor", "buffer_m": 2000}}}], "shots": [{"name": "a", "camera": "orbit"}]}')
	assert_array(provider.errors()).is_empty()
	assert_str(String(provider.imports[0]["provider"])).is_equal("copernicus-glo30")
	assert_float(float(provider.imports[0]["query"]["clip"]["buffer_m"])).is_equal_approx(2000.0, 1e-9)


## T-135 Part C: a `${NAME}` in an import path names an environment variable. Unset, the scenario is skipped; set, its
## value is written into the paths. The variables are read from a dictionary here, so the test never depends on the machine.
func test_an_unset_variable_skips_the_scenario() -> void:
	var scenario := Scenario.parse(
		'{"project": "p.coypu", "imports": [{"kind": "terrain", "paths": ["${COYPU_TEST_DATA}/a.zip", "${COYPU_TEST_DATA}/b.zip"]}, {"kind": "imagery", "path": "${COYPU_TEST_OTHER}/c.png"}], "shots": [{"name": "a", "camera": "orbit"}]}'
	)
	assert_array(scenario.errors()).is_empty()
	var names := scenario.path_variables()
	assert_int(names.size()).is_equal(2)
	assert_str(names[0]).is_equal("COYPU_TEST_DATA")
	assert_str(names[1]).is_equal("COYPU_TEST_OTHER")
	assert_int(scenario.unset_variables({}).size()).is_equal(2)
	assert_int(scenario.unset_variables({"COYPU_TEST_DATA": "", "COYPU_TEST_OTHER": "/opt/coypu-test-data"}).size()).is_equal(1)
	assert_str(scenario.unset_variables({"COYPU_TEST_DATA": "/opt/coypu-test-data"})[0]).is_equal("COYPU_TEST_OTHER")


func test_a_set_variable_is_expanded() -> void:
	var scenario := Scenario.parse(
		'{"project": "p.coypu", "imports": [{"kind": "terrain", "paths": ["${COYPU_TEST_DATA}/a.zip", "relative/b.zip"]}, {"kind": "imagery", "path": "${COYPU_TEST_DATA}/c.png"}], "shots": [{"name": "a", "camera": "orbit"}]}'
	)
	scenario.expand_import_paths({"COYPU_TEST_DATA": "/opt/coypu-test-data"})
	var paths: Array = scenario.imports[0]["paths"]
	assert_str(String(paths[0])).is_equal("/opt/coypu-test-data/a.zip")
	assert_str(String(paths[1])).is_equal("relative/b.zip")
	assert_str(String(scenario.imports[1]["path"])).is_equal("/opt/coypu-test-data/c.png")
	assert_int(scenario.unset_variables({"COYPU_TEST_DATA": "/opt/coypu-test-data"}).size()).is_equal(0)
	assert_str(Scenario.expand_variables("${COYPU_TEST_DATA}/x", {})).is_equal("${COYPU_TEST_DATA}/x")


## T-135 Part C: only the provider failures that say the service or the network could not be reached are skips.
func test_a_network_failure_is_a_skip_and_other_provider_errors_are_not() -> void:
	for message in [
		"Copernicus DEM: https://example.invalid/tile.tif: giving up after 3 attempts (ConnectionError: refused)",
		"ČÚZK download service: giving up after 3 attempts (HTTP 503)",
		"ČÚZK download service: ConnectionError: refused",
		"cannot connect",
		"timed out",
		"connection lost",
		"no request is made while the service cannot be reached (cannot connect); retrying in 40 s",
		"HTTP 503",
	]:
		assert_bool(Scenario.is_unreachable(message, "E_BAD_PARAMS")).append_failure_message("not read as unreachable: %s" % message).is_true()
	# The backend dying is not a provider failure, whatever its wording; nor is a 404 or any other code.
	assert_bool(Scenario.is_unreachable("connection lost", "E_DISCONNECTED")).append_failure_message("the backend dying is a skip").is_false()
	assert_bool(Scenario.is_unreachable("cannot connect", "E_INTERNAL")).append_failure_message("an internal error is a skip").is_false()
	assert_bool(Scenario.is_unreachable("HTTP 404", "E_BAD_PARAMS")).append_failure_message("a 404 is a skip").is_false()
	for message in [
		"Copernicus: request limit of 200 requests reached; fetch refused",
		"no Copernicus DEM tile covers the clip region (open water has none)",
		"ČÚZK orthophoto: refused URL 'https://example.invalid/' (not a ČÚZK host)",
		"the ČÚZK capabilities are not safe, readable XML: unexpected end of file",
		"no ČÚZK sheet overlaps the clip region",
		"clip.type must be 'corridor' or 'bbox', got 'circle'",
	]:
		assert_bool(Scenario.is_unreachable(message, "E_BAD_PARAMS")).append_failure_message("read as unreachable: %s" % message).is_false()


## T-137 B: the project's vertical profile is idealised (`profile_idealised`), and a shot selects its bottom tab. Both need the
## visible shell, as the preset does.
func test_profile_idealised_and_bottom_tab_keys_are_read() -> void:
	var scenario := Scenario.parse(
		'{"project": "p.coypu", "profile_idealised": true, "shots": [{"name": "a", "camera": "orbit", "ui": "visible", "bottom_tab": "profile"}, {"name": "b", "camera": "orbit"}]}'
	)
	assert_array(scenario.errors()).is_empty()
	assert_bool(scenario.profile_idealised).is_true()
	assert_str(scenario.shots[0]["bottom_tab"]).is_equal("profile")
	assert_bool(scenario.shots[1].has("bottom_tab")).is_false()
	assert_bool(Scenario.parse('{"project": "p", "shots": [{"name": "a", "camera": "orbit"}]}').profile_idealised).is_false()


func test_bottom_tab_and_profile_idealised_are_validated() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "bottom_tab": "notes"}'), "bottom_tab must be one of")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "bottom_tab": "profile"}'), 'needs "ui": "visible"')
	_assert_error_mentions(
		Scenario.parse('{"project": "p", "profile_idealised": "yes", "shots": [{"name": "a", "camera": "orbit"}]}'),
		"profile_idealised must be true or false"
	)


## T-137 B: the perf block takes `bottom_tab` as it takes `ui`, and it needs the visible shell like a shot does.
func test_the_perf_block_takes_a_bottom_tab_with_the_visible_shell() -> void:
	var visible := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "cab", "time_s": 0, "rate": 1, "duration_s": 5, "ui": "visible", "bottom_tab": "profile"}}'
	)
	assert_str(visible.perf["bottom_tab"]).is_equal("profile")
	for message: String in visible.errors():
		assert_bool(message.contains("bottom_tab")).append_failure_message("unexpected error: %s" % message).is_false()
	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "cab", "time_s": 0, "duration_s": 5, "bottom_tab": "profile"}}'),
		'bottom_tab needs "ui": "visible"'
	)


## T-135 Part C: the Kralupy scenario is valid, keeps `${COYPU_DATA}` unexpanded for tools/capture.ps1 to fill in, and its
## perf block stays inside the run.
func test_the_kralupy_terrain_scenario_is_valid() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/terrain_kralupy.json")
	assert_str(text).is_not_empty()
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).is_empty()
	assert_int(scenario.imports.size()).is_equal(3)
	assert_int(scenario.shots.size()).is_equal(8)
	assert_str(scenario.shots[5]["name"]).is_equal("kralupy_corridor")
	assert_bool(scenario.profile_idealised).is_true()
	assert_str(scenario.shots[6]["name"]).is_equal("kralupy_profile_km13")
	assert_str(scenario.shots[6]["bottom_tab"]).is_equal("profile")
	assert_str(scenario.shots[6]["ui"]).is_equal("visible")
	assert_str(scenario.shots[7]["name"]).is_equal("kralupy_profile_bridge")
	assert_str(scenario.shots[7]["bottom_tab"]).is_equal("profile")
	assert_bool(scenario.has_perf()).is_true()
	assert_bool(scenario.perf["first"]).is_true()
	var names := scenario.path_variables()
	assert_int(names.size()).is_equal(1)
	assert_str(names[0]).is_equal("COYPU_DATA")
	assert_int(scenario.unset_variables({"COYPU_DATA": "/opt/coypu-test-data"}).size()).is_equal(0)
	scenario.check_against_run(true, 1159.0)
	assert_array(scenario.errors()).is_empty()


func test_source_boundaries_must_be_a_boolean() -> void:
	var on := _shot('{"name": "a", "camera": "orbit", "source_boundaries": true}')
	assert_array(on.errors()).is_empty()
	assert_bool(on.shots[0]["source_boundaries"]).is_true()
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "source_boundaries": "yes"}'), "source_boundaries must be true or false")


## T-135 Part B, review round: a shot can name the most of the frame its scene may fill, and the driver fails it beyond that.
func test_scene_fraction_max_is_a_fraction_and_bounds_the_shot() -> void:
	var bounded := _shot('{"name": "a", "camera": "orbit", "scene_fraction_max": 0.15}')
	assert_array(bounded.errors()).is_empty()
	assert_float(float(bounded.shots[0]["scene_fraction_max"])).is_equal_approx(0.15, 1e-9)
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "scene_fraction_max": 1.5}'), "scene_fraction_max must be between 0 and 1")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "scene_fraction_max": -0.1}'), "scene_fraction_max must be between 0 and 1")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "scene_fraction_max": "low"}'), "scene_fraction_max must be a number")
	assert_bool(_shot('{"name": "a", "camera": "orbit"}').shots[0].has("scene_fraction_max")).is_false()

	assert_str(Scenario.scene_fraction_problem(0.03, 0.15)).is_empty()
	assert_str(Scenario.scene_fraction_problem(0.15, 0.15)).is_empty()
	assert_bool(Scenario.scene_fraction_problem(0.51, 0.15).contains("scene fills more of the frame")).is_true()


func test_the_synthetic_scenario_has_the_profile_shots_and_no_idealised_note() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/terrain_synthetic.json")
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).is_empty()
	assert_bool(scenario.profile_idealised).is_false()
	var profile_shots := 0
	for shot in scenario.shots:
		if shot.get("bottom_tab", "") == "profile":
			profile_shots += 1
			assert_float(float(shot["time_s"])).is_equal_approx(873.0, 1e-9)
	assert_int(profile_shots).is_equal(2)


func test_the_synthetic_scenario_bounds_its_from_below_shot() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/terrain_synthetic.json")
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).is_empty()
	var found := false
	for shot in scenario.shots:
		if shot["name"] == "synthetic_from_below":
			found = true
			assert_float(float(shot["scene_fraction_max"])).is_equal_approx(0.15, 1e-9)
	assert_bool(found).is_true()


func test_the_data_sources_popover_is_a_dialog_name() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "data_sources"}')
	assert_array(scenario.errors()).is_empty()
	assert_str(scenario.shots[0]["dialog"]).is_equal("data_sources")


func test_perf_first_must_be_boolean() -> void:
	var first := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "cab", "time_s": 1.0, "duration_s": 2.0, "first": true}}'
	)
	assert_array(first.errors()).is_empty()
	assert_bool(first.perf["first"]).is_true()
	_assert_error_mentions(
		Scenario.parse(
			'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "cab", "time_s": 1.0, "duration_s": 2.0, "first": "yes"}}'
		),
		"perf: first must be true or false"
	)


## T-136 Part C2: the `import_dialog` block of a shot is read, and its sample files take the samples variable.
func test_an_import_dialog_block_is_read_and_its_files_expand() -> void:
	var scenario := _shot(
		'{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "import", "import_dialog": {"step": "settings", "files": ["${COYPU_TEST_SAMPLES}/a.tif"], "settings": {"horizontal_crs": "EPSG:5514", "clip": "none"}, "crs_query": "Krovak"}}'
	)
	assert_array(scenario.errors()).is_empty()
	var block: Dictionary = scenario.shots[0]["import_dialog"]
	assert_str(String(block["step"])).is_equal("settings")
	assert_str(String(block["settings"]["horizontal_crs"])).is_equal("EPSG:5514")
	assert_str(String(block["settings"]["clip"])).is_equal("none")
	assert_str(String(block["crs_query"])).is_equal("Krovak")
	assert_str(scenario.path_variables()[0]).is_equal("COYPU_TEST_SAMPLES")
	assert_int(scenario.unset_variables({}).size()).is_equal(1)
	scenario.expand_import_paths({"COYPU_TEST_SAMPLES": "/opt/samples"})
	assert_str(String(scenario.shots[0]["import_dialog"]["files"][0])).is_equal("/opt/samples/a.tif")


## T-246: an import dialog block may give an IFC model's insertion point and rotation; a point that is not three numbers is refused.
func test_an_import_dialog_block_reads_the_insertion_point_and_rotation_of_a_model() -> void:
	var scenario := _shot(
		'{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "import", "import_dialog": {"step": "settings", "files": ["m.ifc"], "settings": {"insertion_point": [-746412.5, -1025105.25, 182], "insertion_rotation_deg": 15}}}'
	)
	assert_array(scenario.errors()).is_empty()
	var settings: Dictionary = scenario.shots[0]["import_dialog"]["settings"]
	assert_array(settings["insertion_point"]).is_equal([-746412.5, -1025105.25, 182.0])
	assert_float(float(settings["insertion_rotation_deg"])).is_equal(15.0)
	var visible := '"ui": "visible", "dialog": "import", '
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "settings", "files": ["m.ifc"], "settings": {"insertion_point": [1, 2]}}}' % visible),
		"insertion_point must be [E, N, H]"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "settings", "files": ["m.ifc"], "settings": {"insertion_rotation_deg": "north"}}}' % visible),
		"insertion_rotation_deg must be a number"
	)


func test_an_import_dialog_block_needs_the_import_dialog_and_a_consistent_step() -> void:
	var visible := '"ui": "visible", "dialog": "import", '
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", "import_dialog": {"step": "report", "files": ["x.tif"]}}'),
		'needs "ui": "visible" and "dialog": "import"'
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"files": ["x.tif"]}}' % visible),
		"step must be one of"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "online", "files": ["x.tif"]}}' % visible),
		"the online step takes no files"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "report"}}' % visible),
		"import_dialog step report needs files"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "report", "files": ["x.tif"], "settings": {"clip": "none"}}}' % visible),
		"settings need the settings or result step"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "result", "files": ["x.tif"], "crs_query": "x"}}' % visible),
		"crs_query needs the settings step"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "report", "files": ["x.tif"], "colour": 1}}' % visible),
		"unknown key 'colour'"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "settings", "files": ["x.tif"], "settings": {"clip": "bbox"}}}' % visible),
		'clip must be "none"'
	)


## T-136 Part C2 (review decision 7): the `provider` key chooses an online source, and only on the online step.
func test_an_import_dialog_provider_is_read_for_the_online_step() -> void:
	var visible := '"ui": "visible", "dialog": "import", '
	var scenario := _shot(
		'{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "online", "provider": "cuzk-dmr5g"}}' % visible
	)
	assert_array(scenario.errors()).is_empty()
	assert_str(String(scenario.shots[0]["import_dialog"]["provider"])).is_equal("cuzk-dmr5g")
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "report", "files": ["x.tif"], "provider": "cuzk-dmr5g"}}' % visible),
		"provider needs the online step"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", %s"import_dialog": {"step": "online", "provider": ""}}' % visible),
		"provider must be a non-empty string"
	)


## T-136 Part C2: the nine import shots of ui_shell are valid, and each is a visible shot with the import dialog.
func test_the_ui_shell_import_shots_are_valid() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/ui_shell.json")
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).is_empty()
	var names := PackedStringArray()
	for shot in scenario.shots:
		if shot.has("import_dialog"):
			names.append(String(shot["name"]))
			assert_str(String(shot["dialog"])).is_equal("import")
	assert_int(names.size()).is_equal(9)
	assert_bool(names.has("import_long_crs_engineering")).is_true()
	assert_bool(names.has("import_online_engineering")).is_true()
	assert_bool(names.has("import_online_sandbox")).is_true()
	assert_bool(scenario.path_variables().has("COYPU_CAPTURE_SAMPLES")).is_true()


# --- T-142: the Layers panel's shot keys ---------------------------------------------------------------------------

func test_select_source_and_hidden_sources_are_read_with_the_visible_shell() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_source": "Synthetic cutting", "hidden_sources": ["Synthetic cutting"]}')
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.shots[0]["select_source"])).is_equal("Synthetic cutting")
	assert_array(Array(scenario.shots[0]["hidden_sources"])).contains_exactly(["Synthetic cutting"])


func test_the_source_keys_need_the_visible_shell() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "select_source": "Synthetic cutting"}'), "select_source needs \"ui\": \"visible\"")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "hidden_sources": ["Synthetic cutting"]}'), "hidden_sources needs \"ui\": \"visible\"")


## T-226: `pick_context` names a context kind, needs the visible shell, and selects nothing else.
func test_pick_context_names_a_context_kind_and_needs_the_visible_shell() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "pick_context": "models"}')
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.shots[0]["pick_context"])).is_equal("models")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "pick_context": "models"}'), "pick_context needs \"ui\": \"visible\"")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "pick_context": "terrain"}'), "pick_context must be one of")
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "orbit", "ui": "visible", "pick_context": "models", "select_source": "Synthetic cutting"}'),
		"pick_context selects a context object")


func test_remove_source_dialog_needs_a_source_to_select() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "dialog": "remove_source"}')
	_assert_error_mentions(scenario, 'dialog "remove_source" needs select_source')
	var named := _shot('{"name": "b", "camera": "orbit", "ui": "visible", "dialog": "remove_source", "select_source": "Synthetic orthophoto"}')
	assert_bool(named.is_valid()).append_failure_message(str(named.errors())).is_true()
	assert_str(String(named.shots[0]["dialog"])).is_equal("remove_source")


func test_bad_source_key_values_are_named_as_errors() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_source": "  "}'), "select_source must be a non-empty source name")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "hidden_sources": "Synthetic cutting"}'), "hidden_sources must be a non-empty list of source names")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "hidden_sources": []}'), "hidden_sources must be a non-empty list of source names")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "hidden_sources": [3]}'), "hidden_sources must be a non-empty list of source names")


func test_the_layers_scenario_parses_with_its_six_shots() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/layers.json")
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_int(scenario.shots.size()).is_equal(6)
	assert_int(scenario.imports.size()).is_equal(3)
	assert_str(String(scenario.shots[2]["select_source"])).is_equal("Synthetic cutting")
	# The cutting shots are at the cutting's own time; the shown one moves the camera from the state the selected shot left.
	assert_str(String(scenario.shots[3]["name"])).is_equal("layers_cutting_shown")
	assert_float(float(scenario.shots[3]["time_s"])).is_equal(873.0)
	assert_int(int(scenario.shots[3]["orbit_zoom_notches"])).is_equal(-9)
	assert_that(scenario.shots[3]["orbit_drag_px"]).is_equal(Vector2(0.0, -300.0))
	assert_str(String(scenario.shots[4]["name"])).is_equal("layers_cutting_hidden")
	assert_float(float(scenario.shots[4]["time_s"])).is_equal(873.0)
	assert_bool(scenario.shots[4].has("orbit_zoom_notches")).is_false()
	assert_array(Array(scenario.shots[4]["hidden_sources"])).contains_exactly(["Synthetic cutting"])
	assert_str(String(scenario.shots[5]["dialog"])).is_equal("remove_source")


# --- T-143: the Inspector's shot keys -------------------------------------------------------------------------------------

func test_select_alignment_and_inspector_details_are_read_with_the_visible_shell() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": 0, "inspector_details": true}')
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_int(int(scenario.shots[0]["select_alignment"])).is_equal(0)
	assert_bool(bool(scenario.shots[0]["inspector_details"])).is_true()


func test_the_inspector_keys_need_the_visible_shell() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "select_alignment": 0}'), "select_alignment needs \"ui\": \"visible\"")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "inspector_details": true}'), "inspector_details needs \"ui\": \"visible\"")


func test_select_alignment_is_a_non_negative_whole_number() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": -1}'),
		"select_alignment must not be negative")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": 1.5}'),
		"select_alignment must be a whole number")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": true}'),
		"select_alignment must be a number")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": "  "}'),
		"select_alignment must be a number or an alignment's name")


func test_select_alignment_takes_a_name_as_well_as_an_index() -> void:
	var scenario := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": "Design A (base)"}')
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.shots[0]["select_alignment"])).is_equal("Design A (base)")
	var indexed := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": 2}')
	assert_int(int(indexed.shots[0]["select_alignment"])).is_equal(2)


func test_select_alignment_and_select_source_exclude_each_other() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "select_alignment": 0, "select_source": "Synthetic cutting"}'),
		"select_alignment and select_source both select; give one")


func test_inspector_details_is_true_or_false() -> void:
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "inspector_details": "yes"}'),
		"inspector_details must be true or false")


func test_the_inspector_scenarios_parse_with_their_shots() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/inspector.json")
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_int(scenario.shots.size()).is_equal(5)
	assert_int(scenario.imports.size()).is_equal(3)
	assert_int(int(scenario.shots[1]["select_alignment"])).is_equal(0)
	assert_str(String(scenario.shots[3]["select_source"])).is_equal("Synthetic cutting")
	assert_bool(bool(scenario.shots[3]["inspector_details"])).is_true()
	assert_str(String(scenario.shots[4]["preset"])).is_equal("sandbox")
	var wide := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/inspector_1600.json"))
	assert_bool(wide.is_valid()).append_failure_message(str(wide.errors())).is_true()
	assert_int(wide.shots.size()).is_equal(1)
	assert_bool(bool(wide.shots[0]["inspector_details"])).is_true()


## T-144 A: the `view_mode` and `msaa` shot keys are read, and a value outside their sets is an error.
func test_view_mode_and_msaa_shot_keys_are_read() -> void:
	var text := '{"project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu", "shots": [{"name": "a", "camera": "orbit", "view_mode": "wireframe", "msaa": 2}]}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.shots[0]["view_mode"])).is_equal("wireframe")
	assert_int(int(scenario.shots[0]["msaa"])).is_equal(2)


func test_a_view_mode_or_msaa_outside_its_set_is_an_error() -> void:
	var text := '{"project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu", "shots": [{"name": "a", "camera": "orbit", "view_mode": "hologram", "msaa": 16}]}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).is_false()
	assert_str(str(scenario.errors())).contains("view_mode must be a view mode")
	assert_str(str(scenario.errors())).contains("msaa must be 0, 2, 4 or 8")


## T-144 A: the view modes scenario writes six shots: the two modes, the anti-aliasing off and at 4x on the same far view, and the Mode
## menu open in each preset (review item 8).
func test_the_view_modes_scenario_has_its_six_shots() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/view_modes.json"))
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_vector(Vector2(scenario.resolution)).is_equal(Vector2(1280.0, 680.0))
	assert_int(scenario.imports.size()).is_equal(3)
	assert_int(scenario.shots.size()).is_equal(6)
	assert_str(String(scenario.shots[4]["name"])).is_equal("vm_menu_engineering")
	assert_str(String(scenario.shots[4]["dialog"])).is_equal("view_mode_menu")
	assert_str(String(scenario.shots[4]["preset"])).is_equal("engineering")
	assert_str(String(scenario.shots[5]["name"])).is_equal("vm_menu_sandbox")
	assert_str(String(scenario.shots[5]["dialog"])).is_equal("view_mode_menu")
	assert_str(String(scenario.shots[5]["preset"])).is_equal("sandbox")
	assert_str(String(scenario.shots[0]["name"])).is_equal("vm_realistic")
	assert_str(String(scenario.shots[0]["view_mode"])).is_equal("realistic")
	assert_str(String(scenario.shots[1]["name"])).is_equal("vm_wireframe")
	assert_str(String(scenario.shots[1]["view_mode"])).is_equal("wireframe")
	assert_str(String(scenario.shots[2]["name"])).is_equal("vm_msaa_off")
	assert_int(int(scenario.shots[2]["msaa"])).is_equal(0)
	assert_str(String(scenario.shots[3]["name"])).is_equal("vm_msaa_4")
	assert_int(int(scenario.shots[3]["msaa"])).is_equal(4)
	# Both anti-aliasing shots look at the same far view: neither moves the camera.
	assert_bool(scenario.shots[2].has("orbit_zoom_notches")).is_false()
	assert_bool(scenario.shots[3].has("orbit_zoom_notches")).is_false()


## T-144 B: the `terrain_opacity` shot key and the perf block's `view_mode` and `terrain_opacity` are read; the opacity is a whole percentage
## from 0 to 100, and an X-ray shot names the mode "xray".
func test_terrain_opacity_and_the_perf_view_keys_are_read() -> void:
	var text := '{"project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu", "shots": [{"name": "a", "camera": "cab", '
	text += '"view_mode": "xray", "terrain_opacity": 50}], "perf": {"camera": "cab", "time_s": 1.0, "duration_s": 2.0, '
	text += '"view_mode": "xray", "terrain_opacity": 100}}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.shots[0]["view_mode"])).is_equal("xray")
	assert_int(int(scenario.shots[0]["terrain_opacity"])).is_equal(50)
	assert_str(String(scenario.perf["view_mode"])).is_equal("xray")
	assert_int(int(scenario.perf["terrain_opacity"])).is_equal(100)


func test_a_terrain_opacity_outside_0_to_100_is_an_error() -> void:
	var text := '{"project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu", "shots": [{"name": "a", "camera": "orbit", "terrain_opacity": 120}]}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).is_false()
	assert_str(str(scenario.errors())).contains("terrain_opacity must be 0 to 100")


## T-144 B: the X-ray scenario has its five shots (the cutting in Realistic and in X-ray, the cab in both, the terrain at 50 %) and a cab perf
## block in X-ray; the Realistic perf block is a scenario of its own, since one scenario holds one perf block.
func test_the_xray_scenario_has_its_shots_and_its_xray_perf_block() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/xray.json"))
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_int(scenario.shots.size()).is_equal(5)
	assert_str(String(scenario.shots[0]["name"])).is_equal("xray_cutting_realistic")
	assert_str(String(scenario.shots[0]["view_mode"])).is_equal("realistic")
	assert_str(String(scenario.shots[1]["view_mode"])).is_equal("xray")
	assert_str(String(scenario.shots[2]["camera"])).is_equal("cab")
	assert_str(String(scenario.shots[2]["view_mode"])).is_equal("xray")
	assert_int(int(scenario.shots[4]["terrain_opacity"])).is_equal(50)
	assert_bool(scenario.has_perf()).is_true()
	assert_str(String(scenario.perf["camera"])).is_equal("cab")
	assert_str(String(scenario.perf["view_mode"])).is_equal("xray")


func test_the_realistic_perf_scenario_is_the_same_cab_block_in_realistic() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/xray_perf_realistic.json"))
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_bool(scenario.has_perf()).is_true()
	assert_str(String(scenario.perf["view_mode"])).is_equal("realistic")
	assert_str(String(scenario.perf["camera"])).is_equal("cab")
	assert_float(float(scenario.perf["time_s"])).is_equal_approx(873.0, 1e-6)


## T-144 B review item 8: the real-data scenario loads, keeps the data folder as `${COYPU_DATA}` for tools/capture.ps1 to fill in, and holds the far orbit and cab shots in Realistic and X-ray.
func test_the_xray_kralupy_scenario_is_valid_and_keeps_the_variable() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/xray_kralupy.json")
	assert_str(text).is_not_empty()
	assert_bool(text.contains("${COYPU_DATA}")).is_true()
	assert_bool(text.contains(":/") or text.contains(":\\")).is_false()
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).is_empty()
	assert_int(scenario.imports.size()).is_equal(3)
	assert_int(scenario.shots.size()).is_equal(4)
	assert_str(String(scenario.shots[0]["name"])).is_equal("real_orbit_far_realistic")
	assert_str(String(scenario.shots[1]["view_mode"])).is_equal("xray")
	assert_str(String(scenario.shots[2]["camera"])).is_equal("cab")
	assert_str(String(scenario.shots[3]["view_mode"])).is_equal("xray")
	assert_bool(scenario.path_variables().has("COYPU_DATA")).is_true()


## T-144 C: a shot names its Diagnostics quantity and scale; an unknown one is an error that names the choices.
func test_a_shot_names_its_diagnostics_quantity_and_scale() -> void:
	var text := '{"project": "backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu", "shots": [{"name": "a", "camera": "orbit", '
	text += '"view_mode": "diagnostics", "diagnostics_quantity": "cant", "diagnostics_scale": "limits"}]}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.shots[0]["diagnostics_quantity"])).is_equal("cant")
	assert_str(String(scenario.shots[0]["diagnostics_scale"])).is_equal("limits")


func test_an_unknown_diagnostics_quantity_or_scale_is_an_error() -> void:
	var text := '{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "diagnostics_quantity": "speed", '
	text += '"diagnostics_scale": "bands"}]}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).is_false()
	assert_str(str(scenario.errors())).contains("diagnostics_quantity must be curvature, cant or gradient")
	assert_str(str(scenario.errors())).contains("diagnostics_scale must be ramp or limits")


## T-144 C: the Diagnostics scenario has six shots, curvature, cant and gradient in ramp and in limits, on the Kralupy project (the
## coypu file), with the synthetic imports, and each shot is in Diagnostics. A seventh, a close oblique curvature shot, follows them; an eighth,
## the gradient on the steep stretch of the run (T-146 D review F4), closes the scenario.
func test_the_diagnostics_scenario_has_six_diagnostics_shots_and_a_close_one() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/diagnostics.json"))
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_int(scenario.shots.size()).is_equal(8)
	var pairs := {}
	for shot in scenario.shots:
		assert_str(String(shot["view_mode"])).is_equal("diagnostics")
		pairs["%s/%s" % [shot["diagnostics_quantity"], shot["diagnostics_scale"]]] = true
	assert_int(pairs.size()).is_equal(6)


## Review item 9: the first shot frames the top-down overview at about 1.9 km, the later six do not move, and the close shot is about 500 m.
func test_the_diagnostics_framing_is_the_overview_then_still_then_a_close_oblique() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/diagnostics.json"))
	var first: Dictionary = scenario.shots[0]
	assert_float(float(first["time_s"])).is_equal(800.0)
	assert_int(int(first["orbit_zoom_notches"])).is_equal(33)
	assert_vector(first["orbit_drag_px"]).is_equal(Vector2(0.0, -300.0))
	var overview := OrbitCamera.DEFAULT_DISTANCE_M * pow(1.0 / OrbitCamera.ZOOM_STEP_FACTOR, 33)
	assert_float(overview).is_between(1800.0, 2000.0)
	for index in range(1, 6):
		var shot: Dictionary = scenario.shots[index]
		assert_bool(shot.has("orbit_zoom_notches") or shot.has("orbit_drag_px") or shot.has("focus_station_m")).is_false()
		assert_float(float(shot["time_s"])).is_equal(800.0)
	var close: Dictionary = scenario.shots[6]
	assert_int(int(close["orbit_zoom_notches"])).is_equal(-13)
	assert_float(overview * pow(OrbitCamera.ZOOM_STEP_FACTOR, 13)).is_between(450.0, 550.0)


## T-146 D review F4: the eighth shot is the gradient on the limits scale, at the time the first run's lead is on the steepest station of the
## Kralupy alignment (16551.5 m, minus 82 per mille, t = 1017.07 s).
func test_the_steep_shot_is_the_gradient_limits_at_the_steepest_station() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/diagnostics.json"))
	var steep: Dictionary = scenario.shots[7]
	assert_str(String(steep["name"])).is_equal("diagnostics_gradient_limits_steep")
	assert_str(String(steep["diagnostics_quantity"])).is_equal("gradient")
	assert_str(String(steep["diagnostics_scale"])).is_equal("limits")
	assert_float(float(steep["time_s"])).is_equal_approx(1017.07, 0.005)


## T-144 C review item 8: a perf block can set the Diagnostics quantity and scale, as a shot does.
func test_a_perf_block_takes_the_diagnostics_quantity_and_scale() -> void:
	var text := '{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "perf": {"camera": "orbit", "duration_s": 2.0, "view_mode": "diagnostics", '
	text += '"diagnostics_quantity": "gradient", "diagnostics_scale": "limits"}}'
	var scenario := Scenario.parse(text)
	assert_bool(scenario.is_valid()).append_failure_message(str(scenario.errors())).is_true()
	assert_str(String(scenario.perf["diagnostics_quantity"])).is_equal("gradient")
	assert_str(String(scenario.perf["diagnostics_scale"])).is_equal("limits")


## T-155 Part C: the context scenario parses, names its samples through ${COYPU_CAPTURE_SAMPLES} and never ${COYPU_DATA}, and gives each
## of its orbit, wayside and cab shots frame-time statistics. The orbit shot carries the two context checks.
func test_the_context_kralupy_scenario_is_valid_and_needs_the_samples_not_the_data_folder() -> void:
	var text := FileAccess.get_file_as_string("res://tools/capture/scenarios/context_kralupy.json")
	assert_bool(text.contains("${COYPU_DATA}")).is_false()
	var scenario := Scenario.parse(text)
	assert_array(scenario.errors()).append_failure_message(str(scenario.errors())).is_empty()
	assert_bool(scenario.path_variables().has("COYPU_CAPTURE_SAMPLES")).is_true()
	assert_bool(scenario.path_variables().has("COYPU_DATA")).is_false()
	assert_int(scenario.unset_variables({"COYPU_CAPTURE_SAMPLES": "/tmp/samples"}).size()).is_equal(0)
	# The synthetic cutting is imported as terrain, as the terrain scenarios import it, so the context sits on the ground (B1).
	assert_int(scenario.imports.size()).is_equal(6)
	assert_str(String(scenario.imports[0]["kind"])).is_equal("terrain")
	assert_int(scenario.shots.size()).is_equal(5)
	var cameras: Array[String] = []
	for shot: Dictionary in scenario.shots.slice(0, 3):
		cameras.append(String(shot["camera"]))
		assert_float(float(shot["frame_s"])).is_greater(0.0)
		assert_bool(shot.has("context_checks")).is_equal(String(shot["camera"]) == "orbit")
	assert_array(cameras).is_equal(["orbit", "wayside", "cab"])
	assert_bool(scenario.shots[0]["context_checks"]).is_true()
	# Each tint target has its own station on the cutting (B2), and the two popover shots show the data sources in both presets.
	var poses: Dictionary = scenario.shots[0]["tint_poses"]
	assert_array(poses.keys()).is_equal(["wood_tree", "building", "row_tree", "lake", "river"])
	assert_bool(scenario.shots[3].has("tint_poses")).is_false()
	assert_array([scenario.shots[3]["preset"], scenario.shots[4]["preset"]]).is_equal(["engineering", "sandbox"])
	assert_array([scenario.shots[3]["dialog"], scenario.shots[4]["dialog"]]).is_equal(["data_sources", "data_sources"])


## Round 2: a check pose is placed from the frame table. On a straight track along -Z with identity rotation, left of travel is -X, so
## `lateral_m` 10 puts the eye at x = -10, `height_m` above the track puts it at y, and the aim is the target station's point.
func test_a_tint_pose_places_its_eye_and_aim_on_the_frame() -> void:
	var table := _straight_table()
	var pose := {
		"station_m": 0.0, "lateral_m": 10.0, "height_m": 5.0,
		"target_station_m": 50.0, "target_lateral_m": -4.0, "target_height_m": 1.0,
	}
	var points := CaptureDriver.tint_pose_points(table, pose)
	assert_vector(points[0]).is_equal_approx(Vector3(-10.0, 5.0, 0.0), Vector3(0.001, 0.001, 0.001))
	assert_vector(points[1]).is_equal_approx(Vector3(4.0, 1.0, -50.0), Vector3(0.001, 0.001, 0.001))
	var default_height := CaptureDriver.tint_pose_points(table, {
		"station_m": 0.0, "lateral_m": 0.0, "height_m": 0.0, "target_station_m": 100.0, "target_lateral_m": 0.0, "target_height_m": 0.0,
	})
	assert_vector(default_height[1]).is_equal_approx(Vector3(0.0, 0.0, -100.0), Vector3(0.001, 0.001, 0.001))


## A two-row alignment along -Z from station 0 to 100 with identity rotation, for the frame-table tests.
func _straight_table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "straight", "row_count": 2, "station_start": 0.0, "station_end": 100.0}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, 100.0]),
		"position": PackedVector3Array([Vector3.ZERO, Vector3(0.0, 0.0, -100.0)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]),
		"roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]),
		"cant_mm": PackedFloat32Array([0.0, 0.0]),
		"curvature": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


## Round 2: `tint_poses` is an object of check-camera poses, one per target label. A pose has a camera station and a target station
## that are not negative, and lateral and height offsets; the target's height defaults to 0.
func test_the_tint_poses_are_validated() -> void:
	var fine := _shot('{"name": "a", "camera": "orbit", "context_checks": true, "tint_poses": {"lake": {"station_m": 16006.0, "lateral_m": -28.0, "height_m": 18.0, "target_station_m": 16021.6, "target_lateral_m": -56.8}}}')
	assert_array(fine.errors()).is_empty()
	var pose: Dictionary = fine.shots[0]["tint_poses"]["lake"]
	assert_float(float(pose["target_lateral_m"])).is_equal(-56.8)
	assert_float(float(pose["target_height_m"])).is_equal(0.0)
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "tint_poses": [1]}'), "tint_poses must be an object")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "tint_poses": {"lake": {"station_m": -1, "lateral_m": 0, "height_m": 1, "target_station_m": 1, "target_lateral_m": 0}}}'), "tint_poses lake station_m")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "tint_poses": {"lake": {"station_m": 1, "lateral_m": 0, "height_m": 1, "target_station_m": 1}}}'), "target_lateral_m must be a number")


## T-155 C fix 4: an orbit shot names its view with `orbit_view`: a yaw, a pitch within the rig's range and a distance within its range.
func test_an_orbit_view_is_validated_and_out_of_range_is_an_error() -> void:
	var fine := _shot('{"name": "a", "camera": "orbit", "orbit_view": {"yaw": 0.0, "pitch": 0.35, "distance_m": 90.0}}')
	assert_array(fine.errors()).is_empty()
	var view: Dictionary = fine.shots[0]["orbit_view"]
	assert_float(float(view["yaw"])).is_equal(0.0)
	assert_float(float(view["pitch"])).is_equal(0.35)
	assert_float(float(view["distance_m"])).is_equal(90.0)
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_view": [1]}'), "orbit_view must be an object")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_view": {"yaw": 0.0, "pitch": 2.0, "distance_m": 90.0}}'), "orbit_view pitch")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_view": {"yaw": 0.0, "pitch": 0.35, "distance_m": 0.5}}'), "orbit_view distance_m")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "orbit_view": {"pitch": 0.35, "distance_m": 90.0}}'), "orbit_view yaw must be a number")


## T-155 C fix 5: the orbit view's bounds are inclusive (the rig's minimum and maximum pitch and distance are valid), one step beyond them is
## an error, and an orbit view on a shot that is not an orbit shot is an error, since it would be ignored.
func test_the_orbit_view_bounds_are_inclusive_and_an_orbit_view_is_for_an_orbit_shot_only() -> void:
	var at_bounds := '{"name": "a", "camera": "orbit", "orbit_view": {"yaw": 0.0, "pitch": %s, "distance_m": %s}}'
	assert_array(_shot(at_bounds % ["0.02", "20000"]).errors()).is_empty()
	assert_array(_shot(at_bounds % ["1.45", "1"]).errors()).is_empty()
	_assert_error_mentions(_shot(at_bounds % ["0.01", "90"]), "orbit_view pitch")
	_assert_error_mentions(_shot(at_bounds % ["1.46", "90"]), "orbit_view pitch")
	_assert_error_mentions(_shot(at_bounds % ["0.35", "20000.5"]), "orbit_view distance_m")
	_assert_error_mentions(_shot(at_bounds % ["0.35", "0.9"]), "orbit_view distance_m")
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "wayside", "orbit_view": {"yaw": 0.0, "pitch": 0.35, "distance_m": 90.0}}'),
		"orbit_view is only for an orbit shot"
	)
	_assert_error_mentions(
		_shot('{"name": "a", "camera": "cab", "orbit_view": {"yaw": 0.0, "pitch": 0.35, "distance_m": 90.0}}'),
		"orbit_view is only for an orbit shot"
	)


## T-155 Part C: `context_checks` is true or false, and `frame_s` is a time that is not negative.
func test_the_context_checks_and_frame_time_keys_are_validated() -> void:
	var fine := _shot('{"name": "a", "camera": "orbit", "context_checks": true, "frame_s": 4.5}')
	assert_array(fine.errors()).is_empty()
	assert_bool(fine.shots[0]["context_checks"]).is_true()
	assert_float(float(fine.shots[0]["frame_s"])).is_equal_approx(4.5, 1e-9)
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "context_checks": "yes"}'), "context_checks must be true or false")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "frame_s": -1}'), "frame_s must not be negative")


## T-155 Part C: a picked object matches a target by each key the target names, and a key it does not name is not checked.
func test_a_picked_object_matches_a_tint_target_by_the_keys_the_target_names() -> void:
	var tree_row := {"kind": "vegetation", "subclass": "tree_row", "source_name": "Synthetic tree rows"}
	assert_bool(CaptureDriver.matches_target(tree_row, {"kind": "vegetation", "subclass": "tree_row"})).is_true()
	assert_bool(CaptureDriver.matches_target(tree_row, {"kind": "water", "subclass": "tree_row"})).is_false()
	var wood := {"kind": "vegetation", "subclass": "", "source_name": "Synthetic woods"}
	var wood_target := {"kind": "vegetation", "source_name": "Synthetic woods"}
	assert_bool(CaptureDriver.matches_target(wood, wood_target)).is_true()
	assert_bool(CaptureDriver.matches_target({"kind": "vegetation", "subclass": "", "source_name": "Other"}, wood_target)).is_false()
	assert_bool(CaptureDriver.matches_target({"kind": "water", "subclass": "lake"}, {"kind": "water", "subclass": "river"})).is_false()


## T-155 Part C: the selection check's margin is positive when the selection moves a pixel toward the selection colour, zero when it does
## not move it, and negative when it moves it away.
func test_the_selection_margin_is_positive_toward_the_selection_colour_and_zero_when_unchanged() -> void:
	var plain := Color(0.2, 0.4, 0.2)
	var toward := plain.lerp(ContextMaterials.SELECT_COLOUR, 0.5)
	assert_float(CaptureDriver.tint_margin(plain, toward)).is_greater(0.05)
	assert_float(CaptureDriver.tint_margin(plain, plain)).is_equal_approx(0.0, 1e-9)
	var away := plain.lerp(Color(0.0, 0.0, 1.0), 0.5)
	assert_float(CaptureDriver.tint_margin(plain, away)).is_less(0.0)


## T-174 round 2: a shot names one ribbon tab, and only with the visible shell, since the ribbon is part of it.
func test_a_shot_names_a_ribbon_tab_only_with_the_visible_shell() -> void:
	var shown := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "ribbon_tab": "construct"}')
	assert_str(shown.shots[0]["ribbon_tab"]).is_equal("construct")
	for message: String in shown.errors():
		assert_bool(message.contains("ribbon_tab")).append_failure_message("unexpected error: %s" % message).is_false()
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ribbon_tab": "home"}'), 'ribbon_tab needs "ui": "visible"')
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "ribbon_tab": "files"}'), "ribbon_tab must be one of")
	# Integration 7: the Checks group is the Review tab, and a shot can show it.
	var review := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "ribbon_tab": "review"}')
	assert_bool(review.is_valid()).append_failure_message(str(review.errors())).is_true()
	assert_str(review.shots[0]["ribbon_tab"]).is_equal("review")


## T-170 B2: a shot shows the Animate tab, drives Compute runs through its `runs` block and opens the run picker, only with the visible
## shell; every step is checked.
func test_a_shot_drives_compute_runs_and_opens_the_run_picker_only_with_the_visible_shell() -> void:
	var shown := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "ribbon_tab": "animate", "run_picker": "open",'
		+ ' "runs": {"cancel": true, "await": true, "play": "computed", "edit": "renamed", "compute": "in_progress"}}')
	assert_bool(shown.is_valid()).append_failure_message(str(shown.errors())).is_true()
	assert_str(shown.shots[0]["ribbon_tab"]).is_equal("animate")
	assert_str(shown.shots[0]["run_picker"]).is_equal("open")
	assert_dict(shown.shots[0]["runs"]).is_equal({"cancel": true, "await": true, "play": "computed", "edit": "renamed", "compute": "in_progress"})
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "runs": {"compute": "done"}}'), 'runs and run_picker need "ui": "visible"')
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "runs": {"compute": "later"}}'), "runs.compute must be one of")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "runs": {"recompute": true}}'), "unknown key 'recompute'")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "runs": {"cancel": 1}}'), "runs.cancel must be true or false")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "runs": {"edit": " "}}'), "runs.edit must be")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "run_picker": "closed"}'), 'run_picker must be "open"')
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "runs": {"play": "first"}}'), 'runs.play must be "computed"')


## T-174 round 2: the alignment drag reads its waypoints, presets and timing with defaults, and states its errors.
func test_the_alignment_drag_block_reads_its_path_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "alignment_drag": {"path_m": [[0, 0], [1.5, 300], [3, 40]], "duration_s": 3}}'
	)
	assert_bool(valid.has_alignment_drag()).is_true()
	assert_str(str(valid.alignment_drag["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_int(valid.alignment_drag["pi_index"]).is_equal(1)
	assert_float(valid.alignment_drag["normal_s"]).is_equal_approx(1.0, 1e-9)
	assert_int((valid.alignment_drag["path_m"] as Array).size()).is_equal(3)
	for message: String in valid.errors():
		assert_bool(message.contains("alignment_drag")).append_failure_message("unexpected error: %s" % message).is_false()
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_alignment_drag()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "alignment_drag": {"path_m": [[0.5, 0], [3, 40]], "duration_s": 2, "presets": ["cab"], "normal_s": 2.5}}'
	)
	_assert_error_mentions(bad, "path_m must start at time 0")
	_assert_error_mentions(bad, "path_m runs past duration_s")
	_assert_error_mentions(bad, "presets must name")
	_assert_error_mentions(bad, "normal_s must lie strictly between 0 and duration_s")
	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "alignment_drag": {"path_m": [[0, 0], [1, 1]]}}'),
		"duration_s is required"
	)


## T-176: the design-start block reads its presets and drawing points with defaults, and states its errors.
func test_the_first_hour_block_needs_a_place_and_three_points_and_no_shots() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [], "first_hour": {"place": [1.0, 2.0], "draw_points": [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]}}')
	assert_array(valid.errors()).is_empty()
	assert_bool(valid.has_first_hour()).is_true()
	assert_array(Scenario.parse('{"project": "p.coypu", "shots": [], "first_hour": {"place": [1.0]}}').errors()).has_size(2)
	assert_array(Scenario.parse('{"project": "p.coypu", "shots": []}').errors()).has_size(1)


func test_the_design_start_block_reads_its_points_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "design_start": {}}')
	assert_bool(valid.has_design_start()).is_true()
	assert_str(str(valid.design_start["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_int((valid.design_start["draw_points"] as Array).size()).is_greater_equal(2)
	for message: String in valid.errors():
		assert_bool(message.contains("design_start")).append_failure_message("unexpected error: %s" % message).is_false()
	var chosen := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "design_start": {"presets": ["sandbox"], "draw_points": [[0.1, 0.2], [0.3, 0.4]]}}'
	)
	assert_str(str(chosen.design_start["presets"])).is_equal(str(["sandbox"]))
	assert_str(str(chosen.design_start["draw_points"])).is_equal(str([[0.1, 0.2], [0.3, 0.4]]))
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_design_start()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "design_start": {"presets": ["cab"], "draw_points": [[1.5, 0.2], [0.3]], "extra": 1}}'
	)
	_assert_error_mentions(bad, "presets must name")
	_assert_error_mentions(bad, "draw_points x must be between 0 and 1")
	_assert_error_mentions(bad, "each draw_points entry must be [x, y]")
	_assert_error_mentions(bad, "unknown key 'extra'")
	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "design_start": {"draw_points": [[0.1, 0.2]]}}'),
		"draw_points must be a list of at least two"
	)
	_assert_error_mentions(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "design_start": 3}'), "design_start must be an object")


## T-175: the VPI drag in the profile reads its waypoints and defaults, and states its errors; the shipped scenario is valid.
func test_the_profile_vpi_drag_block_reads_its_path_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "profile_vpi_drag": {"path_px": [[0, 0], [1, 30], [2, 40]], "duration_s": 2}}'
	)
	assert_bool(valid.is_valid()).append_failure_message(str(valid.errors())).is_true()
	assert_bool(valid.has_profile_vpi_drag()).is_true()
	assert_str(str(valid.profile_vpi_drag["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_int(valid.profile_vpi_drag["vpi_index"]).is_equal(2)
	assert_float(valid.profile_vpi_drag["normal_s"]).is_equal_approx(1.0, 1e-9)
	assert_int((valid.profile_vpi_drag["path_px"] as Array).size()).is_equal(3)
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_profile_vpi_drag()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "profile_vpi_drag": {"path_px": [[0.5, 0], [3, 40]], "duration_s": 2, "presets": ["cab"], "normal_s": 2.5, "vpi_index": 0, "speed": 1}}'
	)
	_assert_error_mentions(bad, "path_px must start at time 0")
	_assert_error_mentions(bad, "path_px runs past duration_s")
	_assert_error_mentions(bad, "presets must name")
	_assert_error_mentions(bad, "normal_s must lie strictly between 0 and duration_s")
	_assert_error_mentions(bad, "vpi_index must name an inner VPI")
	_assert_error_mentions(bad, "unknown key 'speed'")
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/profile_vpi_drag.json"))
	assert_bool(shipped.is_valid()).append_failure_message(str(shipped.errors())).is_true()
	assert_bool(shipped.has_profile_vpi_drag()).is_true()


## T-175: the plan view reads its view sizes, and states its errors; the shipped scenario is valid and has three zooms.
func test_the_plan_view_block_reads_its_view_sizes_and_states_its_errors() -> void:
	var valid := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "plan_view": {"view_sizes_m": [5000, 800], "focus_station_m": 1200}}'
	)
	assert_bool(valid.is_valid()).append_failure_message(str(valid.errors())).is_true()
	assert_bool(valid.has_plan_view()).is_true()
	assert_str(str(valid.plan_view["view_sizes_m"])).is_equal(str([5000.0, 800.0]))
	assert_float(valid.plan_view["focus_station_m"]).is_equal(1200.0)
	assert_str(String(valid.plan_view["preset"])).is_equal("engineering")
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_plan_view()).is_false()
	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "plan_view": {"view_sizes_m": []}}'),
		"view_sizes_m must be a non-empty list"
	)
	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "plan_view": {"view_sizes_m": [-3], "preset": "cab"}}'),
		"view_sizes_m must be positive"
	)
	_assert_error_mentions(
		Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "plan_view": {"view_sizes_m": [100], "preset": "cab"}}'),
		"plan_view: preset must be one of"
	)
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/plan_view.json"))
	assert_bool(shipped.is_valid()).append_failure_message(str(shipped.errors())).is_true()
	assert_int((shipped.plan_view["view_sizes_m"] as Array).size()).is_equal(3)


## T-178: the parallel track block takes its side, spacing, PI, drag and distance, with defaults, and states each error.
func test_the_parallel_track_block_reads_its_values_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "parallel_track": {}}')
	assert_bool(valid.has_parallel_track()).is_true()
	assert_str(str(valid.parallel_track["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_int(int(valid.parallel_track["side"])).is_equal(1)
	assert_float(float(valid.parallel_track["spacing_m"])).is_greater(0.0)
	for message: String in valid.errors():
		assert_bool(message.contains("parallel_track")).append_failure_message("unexpected error: %s" % message).is_false()
	var chosen := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "parallel_track": {"presets": ["sandbox"], "side": -1, "spacing_m": 4.5, "pi_index": 2, "drag_east_m": 30, "distance_m": 200}}'
	)
	assert_str(str(chosen.parallel_track["presets"])).is_equal(str(["sandbox"]))
	assert_int(int(chosen.parallel_track["side"])).is_equal(-1)
	assert_float(float(chosen.parallel_track["spacing_m"])).is_equal(4.5)
	assert_int(int(chosen.parallel_track["pi_index"])).is_equal(2)
	assert_float(float(chosen.parallel_track["drag_east_m"])).is_equal(30.0)
	assert_float(float(chosen.parallel_track["distance_m"])).is_equal(200.0)
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "parallel_track": {"side": 0, "spacing_m": -1, "pi_index": -2, "colour": 1}}'
	)
	_assert_error_mentions(bad, "side must be 1")
	_assert_error_mentions(bad, "spacing_m must be positive")
	_assert_error_mentions(bad, "pi_index must not be negative")
	_assert_error_mentions(bad, "unknown key 'colour'")
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_parallel_track()).is_false()


## T-190: the checks block reads its presets and its raised radius, and states its errors; the shipped scenario is valid at 1280 px.
func test_the_checks_block_reads_its_presets_and_states_its_errors() -> void:
	var valid := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "checks": {"presets": ["sandbox"], "radius_min_m": 450}}'
	)
	assert_bool(valid.is_valid()).append_failure_message(str(valid.errors())).is_true()
	assert_bool(valid.has_checks()).is_true()
	assert_array(valid.checks["presets"]).is_equal(["sandbox"])
	assert_float(valid.checks["radius_min_m"]).is_equal(450.0)
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_checks()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "checks": {"presets": ["cab"], "radius_min_m": -1, "pack": "x"}}'
	)
	_assert_error_mentions(bad, "checks: presets must be among")
	_assert_error_mentions(bad, "radius_min_m must be positive")
	_assert_error_mentions(bad, "unknown key 'pack'")
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/checks.json"))
	assert_bool(shipped.is_valid()).append_failure_message(str(shipped.errors())).is_true()
	assert_array(shipped.checks["presets"]).is_equal(["engineering", "sandbox"])


## T-193: the library and placement block reads its presets, array, spacing and trees with defaults, and states its errors; a shot may
## name the Model tab.
func test_the_library_placement_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "library_placement": {"spacing": "0: 40; 1000: 60", "trees": 5000}}')
	assert_bool(valid.has_library_placement()).is_true()
	assert_str(str(valid.library_placement["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_str(String(valid.library_placement["spacing"])).is_equal("0: 40; 1000: 60")
	assert_int(int(valid.library_placement["trees"])).is_equal(5000)
	assert_float(float(valid.library_placement["offset_m"])).is_equal(3.5)
	for message: String in valid.errors():
		assert_bool(message.contains("library_placement")).append_failure_message("unexpected error: %s" % message).is_false()
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_library_placement()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "library_placement": {"presets": ["cab"], "offset_m": -1, "spacing": "", "trees": -3, "extra": 1}}'
	)
	_assert_error_mentions(bad, "presets must name")
	_assert_error_mentions(bad, "offset_m must be positive")
	_assert_error_mentions(bad, "spacing must be a text")
	_assert_error_mentions(bad, "trees must not be negative")
	_assert_error_mentions(bad, "unknown key 'extra'")
	var model := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "ribbon_tab": "model"}')
	assert_str(model.shots[0]["ribbon_tab"]).is_equal("model")


## T-193 Part B: the library placement block's `model` is a repository-relative model file, empty by default; an absolute path, a drive,
## a parent folder or another format is refused. The shipped scenario names a model file the repository holds.
func test_the_library_placement_model_is_a_repository_relative_model_file() -> void:
	var none := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "library_placement": {}}')
	assert_str(String(none.library_placement["model"])).is_empty()
	var named := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "library_placement": {"model": "models/box.glb"}}')
	assert_str(String(named.library_placement["model"])).is_equal("models/box.glb")
	assert_array(Array(named.errors()).filter(func(message: String) -> bool: return message.contains("model must be"))).is_empty()
	for refused: String in ["/models/box.glb", "../box.glb", "models/../../box.glb", "models/box.stl", "res://box.glb", ""]:
		var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "library_placement": {"model": %s}}'
			% JSON.stringify(refused))
		assert_array(Array(bad.errors()).filter(func(message: String) -> bool: return message.contains("model must be"))) \
			.append_failure_message(refused).has_size(1)
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/library_placement.json"))
	assert_bool(shipped.is_valid()).append_failure_message(str(shipped.errors())).is_true()
	var model := String(shipped.library_placement["model"])
	assert_bool(Scenario.is_repository_model(model)).is_true()
	assert_bool(FileAccess.file_exists(ProjectSettings.globalize_path("res://").path_join("..").path_join(model).simplify_path())).is_true()


## T-198: the systems block reads its fields and defaults, and states its errors.
func test_the_systems_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "systems": {"catenary_half_length_m": 300, "cant_mm": 0}}')
	assert_bool(valid.has_systems()).is_true()
	assert_str(str(valid.systems["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_float(float(valid.systems["catenary_half_length_m"])).is_equal(300.0)
	assert_float(float(valid.systems["platform_half_length_m"])).is_equal(100.0)
	assert_float(float(valid.systems["cant_mm"])).is_equal(0.0)
	for message in valid.errors():
		assert_bool(message.contains("systems")).append_failure_message("unexpected error: %s" % message).is_false()
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_systems()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "systems": {"presets": ["cab"], "platform_half_length_m": 0, "cant_mm": -5, "extra": 1}}'
	)
	_assert_error_mentions(bad, "presets must name")
	_assert_error_mentions(bad, "platform_half_length_m must be positive")
	_assert_error_mentions(bad, "cant_mm must not be negative")
	_assert_error_mentions(bad, "unknown key 'extra'")
	var file := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/systems.json"))
	assert_array(Array(file.errors())).is_empty()
	assert_bool(file.has_systems()).is_true()


## T-261: the packs block reads its pack and lengths, with defaults, and states its errors; the chapter's scenario is valid and its pack
## folder is in the repository.
func test_the_packs_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "packs": {"pack": "a/b", "post_view_m": 8}}')
	assert_bool(valid.has_packs()).is_true()
	assert_str(String(valid.packs["pack"])).is_equal("a/b")
	assert_float(float(valid.packs["posts_length_m"])).is_equal(1200.0)
	assert_float(float(valid.packs["post_view_m"])).is_equal(8.0)
	assert_array(Array(valid.errors())).is_empty()
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_packs()).is_false()
	var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "packs": {"posts_length_m": 0, "extra": 1}}')
	_assert_error_mentions(bad, "pack must name the pack's folder")
	_assert_error_mentions(bad, "posts_length_m must be positive")
	_assert_error_mentions(bad, "unknown key 'extra'")
	var file := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/tutorial_33_packs.json"))
	assert_array(Array(file.errors())).is_empty()
	var folder := ProjectSettings.globalize_path("res://").path_join("..").path_join(String(file.packs["pack"])).simplify_path()
	assert_bool(DirAccess.dir_exists_absolute(folder.path_join("layouts"))).is_true()


## T-279: the track_detail block reads its section, places and types, with defaults, and states its errors; the scenario files are valid.
func test_the_track_detail_block_reads_its_types_and_states_its_errors() -> void:
	var head := '{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "track_detail": '
	var valid := Scenario.parse(head + '{"section": "s", "start_m": 50, "types": [{"shot": "t", "overrides": {"sleeper_type": "timber"}}]}}')
	assert_array(Array(valid.errors())).is_empty()
	assert_bool(valid.has_track_detail()).is_true()
	assert_float(float(valid.track_detail["start_m"])).is_equal(50.0)
	assert_float(float(valid.track_detail["length_m"])).is_equal(40.0)
	var bad := Scenario.parse(head + '{"length_m": 0, "look": "noir", "types": [{"shot": "t"}], "extra": 1}}')
	for mention: String in ["section must be named", "length_m must be positive", "look must be one of", "each type must have", "unknown key 'extra'"]:
		_assert_error_mentions(bad, mention)
	for name: String in ["track_detail_1280", "track_detail_street_1280"]:
		var file := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/%s.json" % name))
		assert_array(Array(file.errors())).append_failure_message(name).is_empty()


## T-281: the signs_signals block reads its views and states its errors; the scenario of the pictures is valid.
func test_the_signs_signals_block_reads_its_views_and_states_its_errors() -> void:
	var file := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/signs_signals_1280.json"))
	assert_array(Array(file.errors())).is_empty()
	assert_bool(file.has_signs_signals()).is_true()
	assert_int((file.signs_signals["views"] as Array).size()).is_greater(5)
	var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "signs_signals": {"views": [{"name": "v", "items": [{}], "eye": [1]}], "extra": 1}}')
	_assert_error_mentions(bad, "pack must be named")
	_assert_error_mentions(bad, "an item of view v must be named")
	_assert_error_mentions(bad, "eye of view v must be [ds, y, z]")
	_assert_error_mentions(bad, "unknown key 'extra'")


## T-266: the czech_pack block reads its pack, section, override and cant, with defaults, and states its errors; the chapter's scenario is
## valid and names a pack folder bundled with the backend.
func test_the_czech_pack_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "czech_pack": {"pack": "p", "section": "s", "cant_mm": 180}}')
	assert_bool(valid.has_czech_pack()).is_true()
	assert_str(String(valid.czech_pack["pack"])).is_equal("p")
	assert_str(String(valid.czech_pack["override_parameter"])).is_equal("fill_slope")
	assert_int(int(valid.czech_pack["cant_pi"])).is_equal(1)
	assert_float(float(valid.czech_pack["cant_mm"])).is_equal(180.0)
	assert_array(Array(valid.errors())).is_empty()
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_czech_pack()).is_false()
	var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "czech_pack": {"section": "s", "cant_mm": 0, "override_value": 3, "extra": 1}}')
	_assert_error_mentions(bad, "pack must be named")
	_assert_error_mentions(bad, "cant_mm must be positive")
	_assert_error_mentions(bad, "override_value must be a text")
	_assert_error_mentions(bad, "unknown key 'extra'")
	var file := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/tutorial_35_czech_pack.json"))
	assert_array(Array(file.errors())).is_empty()
	var folder := ProjectSettings.globalize_path("res://").path_join("../backend/packages/design/src/coypu_design/packs").path_join(
		String(file.czech_pack["pack"])).simplify_path()
	assert_bool(DirAccess.dir_exists_absolute(folder.path_join("sections"))).is_true()


## T-278: the materials block reads its pack, its image and the surfaces it dresses, and states its errors; the scenario file is valid
## and names a bundled pack that holds the image.
func test_the_materials_block_reads_its_fields_and_states_its_errors() -> void:
	var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "materials": {"pack": "p", "use": {}, "extra": 1}}')
	_assert_error_mentions(bad, "image must be named")
	_assert_error_mentions(bad, "use must map")
	_assert_error_mentions(bad, "unknown key 'extra'")
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_materials()).is_false()
	var file := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/materials_1280.json"))
	assert_array(Array(file.errors())).is_empty()
	assert_bool(file.has_materials()).is_true()
	var image := ProjectSettings.globalize_path("res://").path_join("../backend/packages/design/src/coypu_design/packs").path_join(
		String(file.materials["pack"])).path_join("materials/images").path_join(String(file.materials["image"])).simplify_path()
	assert_bool(FileAccess.file_exists(image)).is_true()


## T-194: the assembly editor block reads its presets and orbit time, with defaults, and states its errors; the scenario file is valid.
func test_the_assembly_editor_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "assembly_editor": {"presets": ["sandbox"]}}')
	assert_bool(valid.has_assembly_editor()).is_true()
	assert_str(str(valid.assembly_editor["presets"])).is_equal(str(["sandbox"]))
	assert_float(float(valid.assembly_editor["orbit_s"])).is_equal(2.0)
	for message: String in valid.errors():
		assert_bool(message.contains("assembly_editor")).append_failure_message("unexpected error: %s" % message).is_false()
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_assembly_editor()).is_false()
	var invalid := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "assembly_editor": {"presets": ["cab"], "orbit_s": 0, "extra": 1}}')
	_assert_error_mentions(invalid, "assembly_editor: presets must name")
	_assert_error_mentions(invalid, "orbit_s must be positive")
	_assert_error_mentions(invalid, "assembly_editor: unknown key 'extra'")
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/assembly_editor.json"))
	assert_array(Array(shipped.errors())).is_empty()
	assert_str(str(shipped.assembly_editor["presets"])).is_equal(str(["engineering", "sandbox"]))


## T-188: the junction block reads its presets, stations and the flagging edit with defaults, and states its errors; a shot may name
## a tab of the ribbon; the shipped scenarios, at 1600 and at 1280 px, are valid.
func test_the_junction_place_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "junction_place": {"station_m": 2400}}')
	assert_bool(valid.is_valid()).append_failure_message(str(valid.errors())).is_true()
	assert_bool(valid.has_junction_place()).is_true()
	assert_str(str(valid.junction_place["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_float(float(valid.junction_place["station_m"])).is_equal(2400.0)
	assert_float(float(valid.junction_place["spacing_m"])).is_equal(4.0)
	assert_int(int(valid.junction_place["flag_pi"])).is_equal(4)
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_junction_place()).is_false()
	var bad := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "junction_place": {"presets": ["cab"], "station_m": -1, "flag_pi": 0, "kind": 1}}'
	)
	_assert_error_mentions(bad, "junction_place: presets must name")
	_assert_error_mentions(bad, "station_m must be positive")
	_assert_error_mentions(bad, "flag_pi must be an inner PI")
	_assert_error_mentions(bad, "unknown key 'kind'")
	var tab := _shot('{"name": "a", "camera": "orbit", "ui": "visible", "ribbon_tab": "construct"}')
	assert_str(tab.shots[0]["ribbon_tab"]).is_equal("construct")
	for file: String in ["junction_place.json", "junction_place_1280.json"]:
		var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/" + file))
		assert_bool(shipped.is_valid()).append_failure_message("%s: %s" % [file, str(shipped.errors())]).is_true()
		assert_bool(shipped.has_junction_place()).is_true()
	assert_int(Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/junction_place_1280.json")).resolution.x).is_equal(1280)


## T-180: the double-track corridor block reads its section, cant, widening override and camera with defaults, and states its errors;
## the shipped scenarios, at 1600 and at 1280 px, are valid.
func test_the_double_track_section_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse(
		'{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "double_track_section": {"cant_pi": 5, "formation_half_width": "5 m"}}'
	)
	assert_bool(valid.is_valid()).append_failure_message(str(valid.errors())).is_true()
	assert_bool(valid.has_double_track_section()).is_true()
	assert_str(str(valid.double_track_section["presets"])).is_equal(str(["engineering", "sandbox"]))
	assert_int(int(valid.double_track_section["cant_pi"])).is_equal(5)
	assert_str(String(valid.double_track_section["formation_half_width"])).is_equal("5 m")
	assert_str(String(valid.double_track_section["section"])).is_equal("heavy_rail_ballasted_double")
	assert_float(float(valid.double_track_section["spacing_m"])).is_equal(4.0)
	assert_float(float(valid.double_track_section["transition_m"])).is_equal(50.0)
	assert_float(float(valid.double_track_section["boundary_m"])).is_equal(0.0)
	assert_bool(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}]}').has_double_track_section()).is_false()
	var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "double_track_section": '
		+ '{"presets": ["cab"], "spacing_m": -4, "cant_pi": 0, "section": "", "terrain_opacity": 120, "boundary_m": -1, "kind": 1}}')
	_assert_error_mentions(bad, "double_track_section: presets must name")
	_assert_error_mentions(bad, "spacing_m must be positive")
	_assert_error_mentions(bad, "cant_pi must be an inner PI")
	_assert_error_mentions(bad, "section must be a non-empty string")
	_assert_error_mentions(bad, "terrain_opacity must be within 0..100")
	_assert_error_mentions(bad, "boundary_m must not be negative")
	_assert_error_mentions(bad, "unknown key 'kind'")
	for file: String in ["double_track_section.json", "double_track_section_1280.json"]:
		var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/" + file))
		assert_bool(shipped.is_valid()).append_failure_message("%s: %s" % [file, str(shipped.errors())]).is_true()
		assert_bool(shipped.has_double_track_section()).is_true()
	assert_int(Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/double_track_section_1280.json")).resolution.x).is_equal(1280)


## T-203 Part B: the `cross_section_gauge` block takes its presets, outline half width, range and side, has defaults for
## them, and refuses a side other than 1 or -1, a range that does not run upward, and a half width that is not positive.
func test_the_cross_section_gauge_block_takes_its_values_and_refuses_bad_ones() -> void:
	var given := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "ui": "visible"}], "cross_section_gauge": {"presets": ["sandbox"], "half_width_m": 2.5, "range_m": [5000, 5300], "side": 1}}')
	assert_array(given.errors()).is_empty()
	assert_bool(given.has_cross_section_gauge()).is_true()
	assert_int(int(given.cross_section_gauge["side"])).is_equal(1)
	assert_float(float(given.cross_section_gauge["half_width_m"])).is_equal(2.5)
	assert_array(given.cross_section_gauge["presets"]).has_size(1)

	var defaults := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "ui": "visible"}], "cross_section_gauge": {}}')
	assert_array(defaults.errors()).is_empty()
	assert_int(int(defaults.cross_section_gauge["side"])).is_equal(-1)
	assert_array(defaults.cross_section_gauge["presets"]).has_size(2)

	_assert_error_mentions(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "ui": "visible"}], "cross_section_gauge": {"side": 0}}'), "side must be 1 or -1")
	_assert_error_mentions(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "ui": "visible"}], "cross_section_gauge": {"range_m": [5300, 5000]}}'), "must run from low to high")
	_assert_error_mentions(Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "ui": "visible"}], "cross_section_gauge": {"half_width_m": 0}}'), "half_width_m must be positive")


## T-199 item 3: the 1280 px variants of the structures, profile and alignment scenarios, and the Sandbox plan view, are shipped and valid.
func test_the_t199_size_and_preset_variants_of_the_scenarios_are_shipped_and_valid() -> void:
	for file: String in ["structures.json", "structures_1280.json", "profile_vpi_drag.json", "profile_vpi_drag_1280.json",
			"alignment_drag.json", "alignment_drag_1280.json", "plan_view.json", "plan_view_sandbox_1600.json"]:
		var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/" + file))
		assert_bool(shipped.is_valid()).append_failure_message("%s: %s" % [file, str(shipped.errors())]).is_true()
	for file: String in ["structures_1280.json", "profile_vpi_drag_1280.json", "alignment_drag_1280.json"]:
		assert_int(Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/" + file)).resolution.x).append_failure_message(file).is_equal(1280)
	assert_int(Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/plan_view_sandbox_1600.json")).resolution.x).is_equal(1600)


## T-235 A: the shipped output scenario parses, with its stills, panorama, edge pair, colour cube and settling shot.
func test_the_output_scenario_parses_its_output_block_and_its_settling_shot() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/output_kralupy.json"))
	assert_array(Array(scenario.errors())).is_empty()
	assert_bool(scenario.has_output()).is_true()
	var settling: Array = scenario.shots.filter(func(shot: Dictionary) -> bool: return String(shot["name"]) == "output_view")
	assert_bool(bool(settling[0]["wait_settled"])).is_true()
	var stills: Array = scenario.output["stills"]
	assert_int(stills.size()).is_equal(6)
	assert_int((scenario.output["panoramas"] as Array).size()).is_equal(1)
	assert_array(scenario.output["edge_pair"]).is_equal(["still_1920_plain", "still_1920_supersampled"])
	assert_float(float((scenario.output["colour_cube"] as Dictionary)["seam_max"])).is_equal_approx(2.0 / 255.0, 1e-9)


## T-254, contract 3: the output scenario has a shot of the Output panel on its Offline tab, with the visible shell; `output_tab` names one
## of the panel's tabs and needs the visible shell.
func test_the_output_scenario_shows_the_offline_tab_and_a_bad_output_tab_is_refused() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/output_kralupy.json"))
	assert_array(Array(scenario.errors())).is_empty()
	var offline: Array = scenario.shots.filter(func(shot: Dictionary) -> bool: return String(shot["name"]) == "output_offline_tab")
	assert_int(offline.size()).is_equal(1)
	assert_str(String(offline[0]["output_tab"])).is_equal("offline")
	assert_str(String(offline[0]["ui"])).is_equal("visible")
	assert_array(Scenario.OUTPUT_TABS).is_equal(["pictures", "video", "offline"])
	assert_int(Scenario.OUTPUT_TABS.find("offline")).is_equal(OutputMode.TAB_OFFLINE)
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "output_tab": "offline"}'), 'output_tab needs "ui": "visible"')
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "ui": "visible", "output_tab": "renders"}'), "output_tab must be one of")


func test_an_output_block_with_bad_entries_is_refused() -> void:
	var base := '"project": "p", "shots": [{"name": "a", "camera": "orbit", "wait_settled": true}]'
	_assert_error_mentions(Scenario.parse('{%s, "output": 3}' % base), "output must be an object")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"stills": [{"name": "s", "width": 10}]}}' % base), "height")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"stills": [{"name": "s", "width": 10, "height": 10, "supersample": 3}]}}' % base),
			"supersample")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"stills": [{"name": "s", "width": 10, "height": 10}], "edge_pair": ["s", "t"]}}'
			% base), "edge_pair")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"panoramas": [{"name": "p", "width": 64, "size": 1}]}}' % base), "unknown key")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "wait_settled": 1}'), "wait_settled")
	assert_bool(Scenario.parse('{%s}' % base).has_output()).is_false()


## T-235 B: the output scenario's videos and its panel check parse; a video of an unknown kind, without a duration or with an unknown key is
## refused.
func test_the_output_scenario_parses_its_videos_and_a_bad_video_is_refused() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/output_kralupy.json"))
	var videos: Array = scenario.output["videos"]
	assert_array(videos.map(func(video: Dictionary) -> String: return String(video["kind"]))).is_equal(["along_track", "follow_run"])
	assert_float(float(videos[0]["min_frames_per_s"])).is_equal(2.0)
	assert_bool(bool(scenario.output["panels_disjoint"])).is_true()
	var base := '"project": "p", "shots": [{"name": "a", "camera": "orbit"}]'
	var good := '"name": "v", "duration_s": 2, "fps": 30, "width": 1920, "height": 1080'
	_assert_error_mentions(Scenario.parse('{%s, "output": {"videos": [{%s, "kind": "orbit"}]}}' % [base, good]), "kind")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"videos": [{"name": "v", "kind": "follow_run", "fps": 30, "width": 4, "height": 4}]}}'
			% base), "duration_s")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"videos": [{%s, "kind": "follow_run", "speed": 1}]}}' % [base, good]), "unknown key")
	assert_array(Array(Scenario.parse('{%s, "output": {"videos": [{%s, "kind": "along_track"}]}}' % [base, good]).errors())).is_empty()


## T-250 (F219): the cab clip of `output_kralupy` starts where the fine TIN covers the track and checks the camera's clearance; the two
## keys are numbers of 0 or more, and only for a follow_run video.
func test_the_cab_clip_names_its_start_and_its_clearance_and_bad_values_are_refused() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/output_kralupy.json"))
	assert_array(Array(scenario.errors())).is_empty()
	var cab: Dictionary = (scenario.output["videos"] as Array)[1]
	assert_float(float(cab["t_from_s"])).is_equal(880.0)
	assert_float(float(cab["min_clearance_m"])).is_equal(1.0)
	var base := '"project": "p", "shots": [{"name": "a", "camera": "orbit"}]'
	var good := '"name": "v", "duration_s": 2, "fps": 30, "width": 1920, "height": 1080'
	_assert_error_mentions(Scenario.parse('{%s, "output": {"videos": [{%s, "kind": "along_track", "t_from_s": 5}]}}' % [base, good]),
			"only for a follow_run")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"videos": [{%s, "kind": "follow_run", "min_clearance_m": -1}]}}' % [base, good]),
			"min_clearance_m")
	_assert_error_mentions(Scenario.parse('{%s, "output": {"videos": [{%s, "kind": "follow_run", "t_from_s": "x"}]}}' % [base, good]),
			"t_from_s")


## T-245: the context-shadow check is a shot key of the morning orbit of `presentation_kralupy`, a bool and nothing else.
func test_the_presentation_scenario_checks_the_context_shadow_of_its_morning_orbit() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/presentation_kralupy.json"))
	assert_array(Array(scenario.errors())).is_empty()
	var checked: Array[String] = []
	for shot: Dictionary in scenario.shots:
		if bool(shot.get("context_shadow", false)):
			checked.append(String(shot["name"]))
	assert_array(checked).is_equal(["presentation_morning_orbit"])
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "context_shadow": "yes"}'), "context_shadow")


## T-245: a building's box is its walls' plan box at its foot and their height; a building with no walls has none.
func test_the_building_boxes_are_the_walls_plan_boxes_at_their_foot() -> void:
	var positions := PackedVector3Array([
		Vector3(0.0, 2.0, 0.0), Vector3(4.0, 2.0, 0.0), Vector3(4.0, 8.0, -6.0), Vector3(0.0, 8.0, -6.0),
		Vector3(10.0, 1.0, 10.0), Vector3(12.0, 1.0, 10.0), Vector3(12.0, 4.0, 10.0),
	])
	var walls := {"positions": positions, "indices": PackedInt32Array([0, 1, 2, 0, 2, 3, 4, 5, 6]), "object_ranges": PackedInt32Array([0, 6, 6, 9])}
	var boxes := CaptureDriver.building_boxes(walls)
	assert_int(boxes.size()).is_equal(2)
	assert_int(int(boxes[0]["object"])).is_equal(0)
	assert_vector(boxes[0]["centre"]).is_equal(Vector3(2.0, 2.0, -3.0))
	assert_vector(boxes[0]["size"]).is_equal(Vector3(4.0, 6.0, 6.0))
	assert_float(float(boxes[0]["height"])).is_equal(6.0)
	assert_int(int(boxes[1]["object"])).is_equal(2)
	assert_array(CaptureDriver.building_boxes({})).is_empty()


## T-245: the window's luma is the mean of its pixels' Rec. 709 luma, clipped to the image.
func test_the_window_luma_is_the_mean_luma_of_the_window_clipped_to_the_image() -> void:
	var image := Image.create(8, 8, false, Image.FORMAT_RGB8)
	image.fill(Color8(255, 255, 255))
	image.fill_rect(Rect2i(0, 0, 4, 8), Color8(0, 0, 0))
	assert_float(CaptureDriver.window_luma(image, Vector2i(6, 4), 1)).is_equal_approx(1.0, 1e-6)
	assert_float(CaptureDriver.window_luma(image, Vector2i(1, 4), 1)).is_equal_approx(0.0, 1e-6)
	assert_float(CaptureDriver.window_luma(image, Vector2i(4, 4), 1)).is_equal_approx(2.0 / 3.0, 1e-6)
	assert_float(CaptureDriver.window_luma(image, Vector2i(7, 7), 1)).is_equal_approx(1.0, 1e-6)
	assert_float(CaptureDriver.window_luma(image, Vector2i(40, 40), 1)).is_equal(0.0)


## T-245: the context-shadow check stands its samples on the displayed terrain: the height of the tile's grid under the point, in the
## field's frame (the tile's corner is its origin, its rows run north); NaN off every tile.
func test_the_ground_under_a_sample_is_the_terrain_tiles_height() -> void:
	var frame: Node3D = auto_free(Node3D.new())
	add_child(frame)
	frame.position = Vector3(10.0, 0.0, 0.0)
	var tile: TerrainTile = auto_free(TerrainTile.new())
	frame.add_child(tile)
	tile.position = Vector3(-100.0, 0.0, 50.0)
	tile.edge_m = 256.0
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	heights.fill(7.5)
	tile.heights = heights
	var ground := CaptureDriver.ground_under(Vector3(-20.0, 30.0, -40.0), [tile], frame)
	assert_vector(ground).is_equal_approx(Vector3(-20.0, 7.5, -40.0), Vector3(1e-4, 1e-4, 1e-4))
	assert_float(CaptureDriver.ground_under(Vector3(-20.0, 0.0, -40.0), [tile], frame).y).is_equal_approx(7.5, 1e-4)
	assert_bool(is_nan(CaptureDriver.ground_under(Vector3(500.0, 0.0, -40.0), [tile], frame).y)).is_true()
	assert_bool(is_nan(CaptureDriver.ground_under(Vector3(-20.0, 0.0, 80.0), [tile], frame).y)).is_true()


## T-242: the tutorial of chapter 32 is valid: at least six shots at 1280 by 800, opening scenario 2's project from the samples folder,
## with its orbit shots over named designs, its panels and its sheet.
func test_the_tram_tutorial_scenario_is_valid() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/tutorial_tram_1280.json"))
	assert_array(scenario.errors()).is_empty()
	assert_str(scenario.project).is_equal("${COYPU_CAPTURE_SAMPLES}/scenario_2.coypub")
	assert_int(scenario.resolution.x).is_equal(1280)
	assert_int(scenario.resolution.y).is_equal(800)
	assert_int(scenario.shots.size()).is_greater_equal(6)
	var panels := PackedStringArray()
	for shot in scenario.shots:
		panels.append(String(shot.get("panel", "")))
	assert_array(Array(panels)).contains(["checks", "estimate"])
	assert_bool(scenario.shots[-1].has("sheet")).append_failure_message("the sheet shot leaves the page shown, so it is the last").is_true()


## T-242: a shot's `focus_design` names a design, a station and an orbit view within the camera's range, on an orbit shot only; `panel`
## is one of the tutorial's panels and `sheet` the start of a title.
func test_the_tutorial_shot_keys_are_checked() -> void:
	var good := _shot('{"name": "a", "camera": "orbit", "focus_design": {"name": "Track 1", "station_m": 300, "yaw": 0.5, "pitch": 0.6,'
		+ ' "distance_m": 150}, "panel": "estimate", "sheet": "Plan "}')
	assert_array(good.errors()).is_empty()
	assert_dict(good.shots[0]["focus_design"]).is_equal({"name": "Track 1", "station_m": 300.0, "yaw": 0.5, "pitch": 0.6, "distance_m": 150.0})
	assert_str(String(good.shots[0]["panel"])).is_equal("estimate")
	assert_str(String(good.shots[0]["sheet"])).is_equal("Plan ")
	_assert_error_mentions(_shot('{"name": "a", "camera": "cab", "focus_design": {"name": "T", "station_m": 1, "yaw": 0, "pitch": 0.5,'
		+ ' "distance_m": 50}}'), "focus_design is only for an orbit shot")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "focus_design": {"name": "T", "station_m": 1, "yaw": 0, "pitch": 0.5,'
		+ ' "distance_m": 0.1}}'), "distance_m")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "focus_design": {"name": "T", "station_m": -1, "yaw": 0, "pitch": 0.5,'
		+ ' "distance_m": 50}}'), "station_m")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "focus_design": {"name": "T", "station_m": 1, "yaw": 0, "pitch": 0.5,'
		+ ' "distance_m": 50, "roll": 1}}'), "unknown key 'roll'")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "focus_design": "Track 1"}'), "focus_design must be an object")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "panel": "history"}'), "panel must be one of")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": ""}'), "sheet must be")
	# T-285: the issue the checks panel selects.
	var issue := _shot('{"name": "a", "camera": "orbit", "panel": "checks", "panel_issue": "radius.min"}')
	assert_array(issue.errors()).is_empty()
	assert_str(String(issue.shots[0]["panel_issue"])).is_equal("radius.min")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "panel": "estimate", "panel_issue": "radius.min"}'), "panel_issue must be")
	# T-258: a sheet shot's close-up.
	var zoomed := _shot('{"name": "a", "camera": "orbit", "sheet": "Sections ", "sheet_zoom": [0.25, 0.2, 6]}')
	assert_array(zoomed.errors()).is_empty()
	assert_vector(zoomed.shots[0]["sheet_zoom"]).is_equal(Vector3(0.25, 0.2, 6.0))
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet_zoom": [0.5, 0.5, 2]}'), "only for a sheet shot")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_zoom": [0.5, 2]}'), "sheet_zoom must be")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_zoom": [1.5, 0.5, 2]}'), "0 to 1")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_zoom": [0.5, 0.5, 64]}'), "1 to 32")


## T-257: the structures authoring scenario reads its placements and the placement it edits; a placement with a missing station or
## an unknown key, and an edit that names no placement, are errors.
func test_the_structures_authoring_scenario_reads_its_placements() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/structures_authoring.json"))
	assert_array(scenario.errors()).is_empty()
	assert_bool(scenario.has_structures_authoring()).is_true()
	var placements: Array = scenario.structures_authoring["placements"]
	assert_array(placements.map(func(p: Dictionary) -> String: return String(p["family"]))).contains_exactly(
		["tunnel_single_track_lined", "noise_wall_3m", "underpass_box_single_track"])
	assert_float(float(placements[1]["click_side"])).is_equal(-1.0)
	assert_int(int(scenario.structures_authoring["edit"])).is_equal(1)
	var sections: Array = scenario.structures_authoring["section_shots"]
	assert_array(sections.map(func(s: Dictionary) -> String: return String(s["shot"]))).contains_exactly(
		["structures_section_bridge", "structures_section_tunnel", "structures_section_portal", "structures_section_wings"])
	assert_float(float(sections[1]["station"])).is_equal(17500.0)
	var text := '{"project": "p", "shots": [{"name": "a", "camera": "orbit"}], "structures_authoring": {"design_of": "B", "edit": 3,'
	text += ' "placements": [{"family": "noise_wall_3m", "s_to": 10, "view_station": 5, "shot": "w", "yaw": 1}],'
	text += ' "section_shots": [{"station": 5, "shot": ""}, {"shot": "s", "zoom": 2}]}}'
	var bad := Scenario.parse(text)
	_assert_error_mentions(bad, "s_from")
	_assert_error_mentions(bad, "unknown key 'yaw'")
	_assert_error_mentions(bad, "edit must be a placement's index")
	_assert_error_mentions(bad, "section shot's shot must be a non-empty string")
	_assert_error_mentions(bad, "unknown key 'zoom'")
	_assert_error_mentions(bad, "section shot's station")


## T-263: a sheet shot's `sheet_structures` are read with their design, stations and parameters; one outside a sheet shot, without its
## design, with its stations the wrong way round or with an unknown key is an error. The standards capture places its three.
func test_a_sheets_block_may_ask_for_the_index_pictures() -> void:
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/sheets_index_1280.json"))
	assert_array(shipped.errors()).is_empty()
	assert_bool(shipped.sheets["index"]).is_true()
	var plain := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/sheets.json"))
	assert_bool(plain.sheets["index"]).is_false()


func test_a_sheet_shots_structures_are_read_and_checked() -> void:
	var good := _shot('{"name": "a", "camera": "orbit", "sheet": "Plan ", "sheet_structures": [{"family": "noise_wall_3m",'
		+ ' "design": "Track 1", "s_from": 10, "s_to": 50, "parameters": {"side": -1}}]}')
	assert_array(good.errors()).is_empty()
	assert_array(good.shots[0]["sheet_structures"]).is_equal([{"family": "noise_wall_3m", "design": "Track 1", "s_from": 10.0,
		"s_to": 50.0, "parameters": {"side": -1.0}}])
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet_structures": [{"family": "f", "design": "d", "s_from": 1,'
		+ ' "s_to": 2}]}'), "only for a sheet shot")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_structures": [{"family": "f", "s_from": 1,'
		+ ' "s_to": 2}]}'), "design must be a name")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_structures": [{"family": "f", "design": "d",'
		+ ' "s_from": 5, "s_to": 2}]}'), "s_to must be after s_from")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_structures": [{"family": "f", "design": "d",'
		+ ' "s_from": 1, "s_to": 2, "yaw": 1}]}'), "unknown key 'yaw'")
	_assert_error_mentions(_shot('{"name": "a", "camera": "orbit", "sheet": "P", "sheet_structures": []}'), "list of placements")
	var shipped := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/sheets_standards_1280.json"))
	assert_array(shipped.errors()).is_empty()
	var placed: Array = []
	for shot: Dictionary in shipped.shots:
		for placement: Dictionary in shot.get("sheet_structures", []):
			placed.append(placement["family"])
	assert_array(placed).contains_exactly(["bridge_beam_spans_max30", "tunnel_single_track", "noise_wall_3m"])


## T-276: a shot's vehicle block names a set and fills in where the camera stands; what is wrong in it is stated, and the scenario of the
## vehicle pictures is valid and names sets the catalogue holds.
func test_the_vehicle_block_reads_its_fields_and_defaults_and_states_its_errors() -> void:
	var valid := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "vehicle": {"set": "x", "side_deg": 50}}]}')
	assert_array(valid.errors()).is_empty()
	var block: Dictionary = valid.shots[0]["vehicle"]
	assert_str(String(block["set"])).is_equal("x")
	assert_float(float(block["side_deg"])).is_equal(50.0)
	assert_float(float(block["distance_m"])).is_equal(14.0)
	var bad := Scenario.parse('{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit", "vehicle": {"set": "x", "car": "two", "far": 1}}, {"name": "b", "camera": "orbit", "vehicle": {}}]}')
	var text := "\n".join(bad.errors())
	assert_str(text).contains("car must be a number")
	assert_str(text).contains("unknown key 'far'")
	assert_str(text).contains("names a set")
	var pictures := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/vehicles_1280.json"))
	assert_array(pictures.errors()).is_empty()
	for shot in pictures.shots:
		var file := ProjectSettings.globalize_path("res://").path_join("../shared/catalogue/vehicles/%s.json" % shot["vehicle"]["set"])
		assert_bool(FileAccess.file_exists(file)).append_failure_message(file).is_true()


## T-286: the equipment scenario is valid, and a scene without a place, without a point to look at, or with an unknown key is refused.
func test_the_equipment_scenario_is_valid_and_its_scenes_are_checked() -> void:
	var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/equipment_1280.json"))
	assert_array(scenario.errors()).is_empty()
	assert_bool(scenario.has_equipment()).is_true()
	assert_int((scenario.equipment["scenes"] as Array).size()).is_equal(3)
	assert_str(scenario.equipment["library_group"]).is_equal("platform")
	var one := '{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "equipment": {"scenes": [%s]}}'
	assert_array(Scenario.parse(one % '{"name": "s", "at": "end", "eye": [0, 1, 2], "look": [1, 2, 3]}').errors()).is_empty()
	_assert_error_mentions(Scenario.parse(one % '{"name": "s", "at": "middle", "eye": [0, 1, 2], "look": [1, 2, 3]}'), "straight or end")
	_assert_error_mentions(Scenario.parse(one % '{"name": "s", "at": "end", "eye": [0, 1], "look": [1, 2, 3]}'), "eye must be")
	_assert_error_mentions(Scenario.parse(one % '{"name": "s", "at": "end", "eye": [0, 1, 2], "look": [1, 2, 3], "zoom": 1}'), "zoom")
	_assert_error_mentions(Scenario.parse(one % ""), "scenes must not be empty")


## T-321: the scenarios of the section editor are valid, in both languages; a text for a station, or an unknown key, is refused.
func test_the_section_table_scenarios_are_valid() -> void:
	for held: Array in [["section_tables_1280", "", 1280], ["section_tables_cs_1280", "cs", 1280], ["section_tables_1920", "", 1920], ["section_tables_cs_1920", "cs", 1920]]:
		var scenario := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/%s.json" % held[0]))
		assert_array(scenario.errors()).is_empty()
		assert_str(scenario.locale).is_equal(held[1])
		assert_int(scenario.resolution.x).is_equal(held[2])
		assert_float(float(scenario.section_tables["station"])).is_greater(0.0)
	var one := '{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "section_tables": {"section": "s", "parameter": "p", "search": "c", "to": "1 m", "preset": "engineering", "stay_m": 30.0, "curve_radius_m": 377.0, "station": %s}}'
	_assert_error_mentions(Scenario.parse(one % '"here"'), "station must be a number")
	_assert_error_mentions(Scenario.parse(one % '12.0, "zoom": 1'), "zoom")


## T-311: the two timetable scenarios are valid and name the same number of stops; one stop, or an unknown key, is refused.
func test_the_timetable_scenarios_are_valid() -> void:
	var english := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/timetable_1280.json"))
	var czech := Scenario.parse(FileAccess.get_file_as_string("res://tools/capture/scenarios/timetable_cs_1280.json"))
	for scenario: Scenario in [english, czech]:
		assert_array(scenario.errors()).is_empty()
		assert_int((scenario.timetable["stops"] as Array).size()).is_equal(13)
	assert_str(czech.locale).is_equal("cs")
	var one := '{"project": "p.coypu", "shots": [{"name": "a", "camera": "orbit"}], "timetable": {"name": "n", "line": "l", "note": "", "stops": %s}}'
	_assert_error_mentions(Scenario.parse(one % '["A"]'), "two stops")
	_assert_error_mentions(Scenario.parse(one % '["A", "B"], "zoom": 1'), "zoom")

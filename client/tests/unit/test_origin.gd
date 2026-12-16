extends GdUnitTestSuite
## Golden-pinned mapping tests for `Origin` (T-103): reproduces every point and frame in
## `shared/golden/origin_mapping.json` and checks the to_godot/from_godot round trip. No backend, no
## network — must stay fast enough for `-a tests/unit`.
##
## Tolerance: both sides of every comparison below are Godot [Vector3]/[Basis] values, i.e. already
## rounded to the engine's single-precision `real_t` by the time they are compared. `Origin` does its
## own arithmetic in GDScript's 64-bit `float` and only rounds once, at the point a Vector3 is
## constructed — the same point the golden fixture itself was generated at (`points_to_godot(...,
## dtype=np.float64)` in `tools/make_golden.py`) — so both sides round the same underlying double to the
## same nearest `real_t` value and land on it exactly; 1e-9 is therefore met with room to spare, not by
## loosening the check.

const _TOLERANCE := Vector3(1e-9, 1e-9, 1e-9)

var _golden: Dictionary


func before() -> void:
	_golden = GoldenLoader.load_golden("origin_mapping")


func before_test() -> void:
	Origin.set_base_point(0.0, 0.0, 0.0)


## The suite-level check (T-199 item 8): every test of this suite ends with Origin's base point at the zero it started with. A test that
## sets another base point restores it (see [method _restore_base_point]). One that does not fails here, and the base point is cleared
## so the next test and the next suite start from the engine's default.
func after_test() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	var left := Origin.base_point()
	assert_bool(Origin.has_base_point() and left.is_zero_approx()).append_failure_message(
		"the test left Origin's base point at %s" % str(left)
	).is_true()
	Origin.clear_base_point()


func test_golden_fixture_loaded() -> void:
	assert_bool(_golden.is_empty()).is_false()


func _set_base_point_from_golden() -> void:
	var base: Dictionary = _golden.get("base_point", {})
	Origin.set_base_point(base.get("easting", 0.0), base.get("northing", 0.0), base.get("height", 0.0))


func _restore_base_point() -> void:
	Origin.set_base_point(0.0, 0.0, 0.0)


func test_to_godot_reproduces_every_golden_point() -> void:
	_set_base_point_from_golden()
	var points: Array = _golden.get("points", [])
	assert_int(points.size()).is_greater(0)

	for entry: Dictionary in points:
		var enh: Array = entry["enh"]
		var expected_godot: Array = entry["godot"]
		var computed := Origin.to_godot(enh[0], enh[1], enh[2])
		var expected := Vector3(expected_godot[0], expected_godot[1], expected_godot[2])
		assert_vector(computed).append_failure_message(
			"enh=%s expected=%s computed=%s" % [enh, expected, computed]
		).is_equal_approx(expected, _TOLERANCE)
	_restore_base_point()

func test_from_godot_reproduces_every_golden_point() -> void:
	_set_base_point_from_golden()
	var points: Array = _golden.get("points", [])

	for entry: Dictionary in points:
		var enh: Array = entry["enh"]
		var godot_xyz: Array = entry["godot"]
		var local := Vector3(godot_xyz[0], godot_xyz[1], godot_xyz[2])
		var computed := Origin.from_godot(local)
		var expected := Vector3(enh[0], enh[1], enh[2])
		assert_vector(computed).append_failure_message(
			"godot=%s expected(enh)=%s computed=%s" % [godot_xyz, expected, computed]
		).is_equal_approx(expected, _TOLERANCE)
	_restore_base_point()

func test_round_trip_from_godot_of_to_godot_matches_source_point() -> void:
	_set_base_point_from_golden()
	var points: Array = _golden.get("points", [])

	for entry: Dictionary in points:
		var enh: Array = entry["enh"]
		var round_tripped := Origin.from_godot(Origin.to_godot(enh[0], enh[1], enh[2]))
		var expected := Vector3(enh[0], enh[1], enh[2])
		assert_vector(round_tripped).append_failure_message(
			"enh=%s round_tripped=%s" % [enh, round_tripped]
		).is_equal_approx(expected, _TOLERANCE)
	_restore_base_point()

func test_basis_from_frame_reproduces_every_golden_frame() -> void:
	var frames: Array = _golden.get("frames", [])
	assert_int(frames.size()).is_greater(0)

	for entry: Dictionary in frames:
		var tangent_arr: Array = entry["tangent"]
		var left_arr: Array = entry["left"]
		var up_arr: Array = entry["up"]
		var columns: Array = entry["godot_basis_columns"]

		var basis := Origin.basis_from_frame(
			Vector3(tangent_arr[0], tangent_arr[1], tangent_arr[2]),
			Vector3(left_arr[0], left_arr[1], left_arr[2]),
			Vector3(up_arr[0], up_arr[1], up_arr[2]),
		)

		var expected_right := Vector3(columns[0][0], columns[0][1], columns[0][2])
		var expected_up := Vector3(columns[1][0], columns[1][1], columns[1][2])
		var expected_back := Vector3(columns[2][0], columns[2][1], columns[2][2])

		assert_vector(basis.x).append_failure_message("right column").is_equal_approx(
			expected_right, _TOLERANCE
		)
		assert_vector(basis.y).append_failure_message("up column").is_equal_approx(expected_up, _TOLERANCE)
		assert_vector(basis.z).append_failure_message("back column").is_equal_approx(
			expected_back, _TOLERANCE
		)


func test_set_base_point_marks_it_present_and_base_point_reads_it_back() -> void:
	Origin.set_base_point(1.0, 2.0, 3.0)
	assert_bool(Origin.has_base_point()).is_true()
	assert_vector(Origin.base_point()).is_equal_approx(Vector3(1.0, 2.0, 3.0), Vector3(1e-4, 1e-4, 1e-4))
	_restore_base_point()

func test_set_base_point_emits_base_point_changed() -> void:
	# `false`: Origin is the shared autoload singleton, not a test-owned instance — it must not be
	# auto_free()'d when the test ends.
	var monitored := monitor_signals(Origin, false)
	Origin.set_base_point(5.0, 6.0, 7.0)
	await assert_signal(monitored).is_emitted("base_point_changed", [5.0, 6.0, 7.0])
	_restore_base_point()


## The floating origin (T-233, contract 3.1 to 3.3, 3.6, 3.7): the render origin starts at zero, is subtracted in float64, is
## rounded to whole metres, and follows the viewpoint only when auto_shift is on.

func _reset_render_origin() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func test_render_origin_is_zero_until_the_first_shift() -> void:
	_reset_render_origin()
	assert_vector(Vector3(Origin.render_origin()[0], Origin.render_origin()[1], Origin.render_origin()[2])).is_equal(Vector3.ZERO)
	assert_vector(Origin.local(12.5, -3.0, 4.0)).is_equal(Vector3(12.5, -3.0, 4.0))


func test_shift_to_rounds_each_component_to_whole_metres() -> void:
	_reset_render_origin()
	Origin.shift_to(1500.4, 0.0, -1500.6)
	var origin := Origin.render_origin()
	assert_float(origin[0]).is_equal(1500.0)
	assert_float(origin[1]).is_equal(0.0)
	assert_float(origin[2]).is_equal(-1501.0)
	_reset_render_origin()


func test_shift_to_emits_origin_shifted_once_with_the_whole_metre_delta() -> void:
	_reset_render_origin()
	var deltas: Array = []
	var record := func(delta: Vector3) -> void: deltas.append(delta)
	Origin.origin_shifted.connect(record)
	Origin.shift_to(1500.4, 0.0, -1500.6)
	Origin.origin_shifted.disconnect(record)
	assert_int(deltas.size()).is_equal(1)
	assert_vector(deltas[0]).is_equal(Vector3(1500.0, 0.0, -1501.0))
	_reset_render_origin()


func test_local_of_subtracts_the_render_origin_in_float64() -> void:
	_reset_render_origin()
	Origin.shift_to(1000.0, 2.0, -1000.0)
	var anchor := PackedFloat64Array([1500.25, 2.5, -1200.75])
	assert_vector(Origin.local_of(anchor)).is_equal_approx(Vector3(500.25, 0.5, -200.75), Vector3(1e-4, 1e-4, 1e-4))
	_reset_render_origin()


func test_render_to_base_adds_the_render_origin_and_from_render_maps_to_enh() -> void:
	# A base point of whole metres, so every value below is exact in float64 and in float32.
	Origin.set_base_point(1000.0, 2000.0, 300.0)
	_reset_render_origin()
	Origin.shift_to(1000.0, 2.0, -1000.0)
	var base := Origin.render_to_base(Vector3(500.0, 0.5, -200.0))
	assert_float(base[0]).is_equal(1500.0)
	assert_float(base[1]).is_equal(2.5)
	assert_float(base[2]).is_equal(-1200.0)
	var enh := Origin.from_render(Vector3(500.0, 0.5, -200.0))
	assert_float(enh[0]).is_equal(2500.0)
	assert_float(enh[1]).is_equal(3200.0)
	assert_float(enh[2]).is_equal(302.5)
	_reset_render_origin()
	_restore_base_point()


func test_follow_does_nothing_while_auto_shift_is_off() -> void:
	_reset_render_origin()
	assert_bool(Origin.follow(Vector3(5000.0, 0.0, 0.0))).is_false()
	assert_vector(Vector3(Origin.render_origin()[0], Origin.render_origin()[1], Origin.render_origin()[2])).is_equal(Vector3.ZERO)


## Exactly SHIFT_DISTANCE_M away is not farther than it: the origin stays; a metre beyond moves it (T-233, contract 3.5).
func test_follow_at_exactly_the_shift_distance_does_not_move_the_origin() -> void:
	_reset_render_origin()
	Origin.auto_shift = true
	assert_bool(Origin.follow(Vector3(Origin.SHIFT_DISTANCE_M, 0.0, 0.0))).is_false()
	assert_bool(Origin.follow(Vector3(Origin.SHIFT_DISTANCE_M + 1.0, 0.0, 0.0))).is_true()


func test_follow_moves_the_origin_past_the_shift_distance_only() -> void:
	_reset_render_origin()
	Origin.auto_shift = true
	assert_bool(Origin.follow(Vector3(1000.0, 0.0, 0.0))).is_false()
	assert_bool(Origin.follow(Vector3(1100.4, 0.0, 0.0))).is_true()
	assert_float(Origin.render_origin()[0]).is_equal(1100.0)
	_reset_render_origin()


func test_follow_measures_from_the_render_origin_not_the_base_point() -> void:
	_reset_render_origin()
	Origin.auto_shift = true
	Origin.shift_to(15000.0, 0.0, 0.0)
	# 200 m from the render origin, 15 km from the base point: no shift.
	assert_bool(Origin.follow(Vector3(200.0, 0.0, 0.0))).is_false()
	assert_float(Origin.render_origin()[0]).is_equal(15000.0)
	_reset_render_origin()


func test_a_moved_base_point_resets_the_render_origin_and_says_so() -> void:
	_reset_render_origin()
	Origin.shift_to(1200.0, 0.0, 0.0)
	var deltas: Array = []
	var record := func(delta: Vector3) -> void: deltas.append(delta)
	Origin.origin_shifted.connect(record)
	Origin.set_base_point(5.0, 6.0, 7.0)
	Origin.origin_shifted.disconnect(record)
	assert_vector(Vector3(Origin.render_origin()[0], Origin.render_origin()[1], Origin.render_origin()[2])).is_equal(Vector3.ZERO)
	assert_int(deltas.size()).is_equal(1)
	assert_vector(deltas[0]).is_equal(Vector3(-1200.0, 0.0, 0.0))
	_restore_base_point()

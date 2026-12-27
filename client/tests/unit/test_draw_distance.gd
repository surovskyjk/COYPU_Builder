extends GdUnitTestSuite
## The drawing distance (T-340): its presets, the limits that follow it, the haze's curve and the tiles a terrain chooses with it.


func before_test() -> void:
	DrawDistance.reset()


func after_test() -> void:
	DrawDistance.reset()


func test_a_distance_is_whole_metres_in_the_range() -> void:
	assert_int(DrawDistance.clamp_m(1499.6)).is_equal(1500)
	assert_int(DrawDistance.clamp_m(3.0)).is_equal(DrawDistance.LEAST_M)
	assert_int(DrawDistance.clamp_m(1.0e9)).is_equal(DrawDistance.MOST_M)


func test_the_panels_button_goes_round_the_presets() -> void:
	assert_int(DrawDistance.next_preset(DrawDistance.NEAR_M)).is_equal(DrawDistance.MEDIUM_M)
	assert_int(DrawDistance.next_preset(DrawDistance.MEDIUM_M)).is_equal(DrawDistance.FULL_M)
	assert_int(DrawDistance.next_preset(DrawDistance.FULL_M)).is_equal(DrawDistance.NEAR_M)
	assert_int(DrawDistance.next_preset(700)).is_equal(DrawDistance.NEAR_M)


## Every mode's default leaves the separate limits as they were; a shorter distance shortens them, never past itself, and 0 stays none.
func test_the_separate_limits_follow() -> void:
	for mode in DrawDistance.MODES:
		DrawDistance.use(mode, float(DrawDistance.DEFAULTS[mode]))
		assert_float(DrawDistance.limit(600.0)).is_equal_approx(600.0, 1e-6)
	DrawDistance.use(DrawDistance.WALK, 1500.0)
	var short := DrawDistance.limit(600.0)
	assert_float(short).is_between(200.0, 599.0)
	assert_float(DrawDistance.limit(9000.0)).is_equal(1500.0)
	assert_float(DrawDistance.limit(0.0)).is_equal(0.0)
	DrawDistance.use(DrawDistance.WALK, 20000.0)
	assert_float(DrawDistance.limit(600.0)).is_equal(600.0)


## Zooming out never takes what stands round the place looked at: a shortened limit counts on from there, up to the thing's own.
func test_the_limits_count_from_the_place_looked_at() -> void:
	for setting: float in [500.0, 1500.0, 5000.0]:
		for away: float in [0.0, 40.0, 700.0, 2900.0, 15000.0]:
			DrawDistance.use(DrawDistance.VIEW, setting)
			var near := DrawDistance.limit(3000.0)
			DrawDistance.use(DrawDistance.VIEW, setting, away)
			assert_float(DrawDistance.track_limit(3000.0)).append_failure_message("%.0f m, %.0f m away" % [setting, away]).is_between(minf(near + away, 3000.0), 3000.0)
			assert_float(DrawDistance.limit(0.0)).is_equal(0.0)
	# At the default nothing changes, whatever the way, so nobody is told of a zoom.
	DrawDistance.use(DrawDistance.VIEW, 20000.0)
	assert_bool(DrawDistance.use(DrawDistance.VIEW, 20000.0, 3000.0)).is_false()
	assert_float(DrawDistance.limit(3000.0)).is_equal(3000.0)
	# A shortened one is told in steps, not at every metre.
	var told := 0
	for metre in range(100, 1100):
		told += int(DrawDistance.use(DrawDistance.VIEW, 1500.0, metre))
	assert_int(told).is_between(5, 13)


## What is loaded stays by the table's own measure: the user's distance, or what one pull of the hand crosses.
func test_what_is_kept_is_more_than_the_tables_edge() -> void:
	DrawDistance.set_reach(1000.0)
	assert_float(DrawDistance.keep()).is_equal_approx(1150.0, 1e-6)
	assert_float(DrawDistance.table_keep(20000.0, 361.0, 500.0)).is_greater_equal(20000.0)
	assert_float(DrawDistance.table_keep(1500.0, 1500.0, 5000.0)).is_greater_equal(1500.0 + 0.6 * 5000.0)
	DrawDistance.set_reach(361.0, Vector3.ZERO, 0.0, 23000.0)
	assert_float(DrawDistance.keep()).is_equal(23000.0)


## On the table the eye is far above a small model, so the track shows at least as far as the model reaches from the eye.
func test_the_track_shows_across_the_whole_table() -> void:
	DrawDistance.use(DrawDistance.TABLE, 20000.0)
	DrawDistance.set_reach(4000.0, Vector3.ZERO, 9000.0)
	assert_float(DrawDistance.track_limit(600.0)).is_equal(9000.0)
	DrawDistance.set_reach(4000.0)
	assert_float(DrawDistance.track_limit(600.0)).is_equal_approx(600.0, 1e-6)


func test_the_mode_in_use_decides() -> void:
	assert_that(DistanceWiring.mode_of(CameraManager.Mode.ORBIT, null, false)).is_equal(DrawDistance.VIEW)
	assert_that(DistanceWiring.mode_of(CameraManager.Mode.CAB, null, false)).is_equal(DrawDistance.CAB)
	assert_that(DistanceWiring.mode_of(CameraManager.Mode.FRONT, null, false)).is_equal(DrawDistance.CAB)
	assert_that(DistanceWiring.mode_of(CameraManager.Mode.WAYSIDE, null, false)).is_equal(DrawDistance.WALK)
	assert_that(DistanceWiring.mode_of(CameraManager.Mode.CAB, null, true)).append_failure_message("a camera path").is_equal(DrawDistance.VIEW)
	var rig: XrRig = auto_free(XrRig.new())
	for pair: Array in [[XrRig.Mode.CAB, DrawDistance.CAB], [XrRig.Mode.FRONT, DrawDistance.CAB], [XrRig.Mode.TABLE, DrawDistance.TABLE],
			[XrRig.Mode.WALK, DrawDistance.WALK]]:
		rig.mode = pair[0]
		assert_that(rig.distance_mode()).append_failure_message("the panel's button").is_equal(pair[1])
		assert_that(DistanceWiring.mode_of(CameraManager.Mode.ORBIT, rig, false)).is_equal(pair[1])


func test_a_change_is_told_once() -> void:
	assert_bool(DrawDistance.use(DrawDistance.CAB, 3000.0)).is_true()
	assert_bool(DrawDistance.use(DrawDistance.CAB, 3000.0)).is_false()


## The haze is none near the eye, whole at the end, and only grows between; the engineering look's starts at 70 %.
func test_the_haze_ends_the_land() -> void:
	for reach: float in [500.0, 1500.0, 5000.0, 20000.0]:
		for plain: bool in [false, true]:
			assert_float(DrawDistance.haze_at(0.0, reach, plain)).is_equal(0.0)
			assert_float(DrawDistance.haze_at(reach, reach, plain)).is_equal(1.0)
			var before := 0.0
			for step in 21:
				var now := DrawDistance.haze_at(reach * step / 20.0, reach, plain)
				assert_float(now).is_greater_equal(before)
				before = now
		assert_float(DrawDistance.haze_at(0.69 * reach, reach, true)).is_equal(0.0)


func test_the_environment_gets_the_haze_and_the_plan_gets_none() -> void:
	var environment := Environment.new()
	DrawDistance.set_haze(environment, 5000.0, true)
	assert_int(environment.fog_mode).is_equal(Environment.FOG_MODE_DEPTH)
	assert_float(environment.fog_depth_end).is_equal(5000.0)
	assert_float(environment.fog_depth_begin).is_equal(3500.0)
	DrawDistance.set_haze(environment, 5000.0, false)
	assert_float(environment.fog_depth_begin).append_failure_message("a new look with the same reach changes the haze").is_equal(0.0)
	DrawDistance.set_haze(environment, INF, false)
	assert_float(environment.fog_depth_end).is_greater(1.0e8)


## Acceptance 7: with a shorter reach a terrain chooses fewer tiles, all of them within it, and the near ones as before.
func test_a_shorter_reach_chooses_fewer_tiles() -> void:
	var lists := {}
	for level in 5:
		var edge := 512.0 * (1 << level)
		var tiles := {}
		for ix in 64 >> level:
			for iy in 64 >> level:
				tiles[Vector2i(ix, iy)] = {"edge_m": edge, "tile_origin": Vector3(ix * edge, 0.0, -iy * edge)}
		lists[level] = tiles
	var eye := Vector3(16384.0, 50.0, -16384.0)
	var before := TerrainLod.select_tiles(eye, lists)
	var last := before.size() + 1
	for reach: float in [30000.0, 5000.0, 1500.0]:
		var chosen := TerrainLod.select_tiles(eye, lists, TerrainLod.DEFAULT_SPLIT_FACTOR, reach)
		assert_int(chosen.size()).is_less(last)
		assert_int(chosen.size()).is_greater(0)
		last = chosen.size()
		for key: Vector3i in chosen:
			var edge := 512.0 * (1 << key.x)
			var near := Vector2(clampf(eye.x, key.y * edge, (key.y + 1) * edge) - eye.x, clampf(-eye.z, key.z * edge, (key.z + 1) * edge) + eye.z)
			assert_float(near.length()).is_less_equal(reach)


## The dip is where the land ends below the horizon, to a step; an eye low over the land has none, so its sky is as it was.
func test_the_horizon_reaches_down_to_the_lands_end() -> void:
	assert_float(DaySky.dip_for(0.0, 5000.0)).is_equal(0.0)
	assert_float(DaySky.dip_for(-4.0, 5000.0)).is_equal(0.0)
	for height: float in [2.0, 50.0, 150.0]:
		assert_float(DaySky.dip_for(height, 20000.0)).append_failure_message("%.0f m up" % height).is_equal(0.0)
	for height: float in [300.0, 600.0, 1700.0, 4000.0]:
		assert_float(DaySky.dip_for(height, 5000.0)).is_equal_approx(height / 5000.0, DaySky.DIP_STEP * 0.5 + 1e-6)
	assert_float(DaySky.dip_for(1.0e6, 500.0)).is_equal(0.95)

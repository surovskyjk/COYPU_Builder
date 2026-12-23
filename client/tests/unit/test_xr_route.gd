extends GdUnitTestSuite
## The VR route player (T-240, contract 1; acceptance 1), headless on [MockXRInterface]. The scenario-1 route file is played on a
## synthetic straight track that reaches about 14 km from the base point, with the render origin following the head:
## - the segments run in order, each for its duration within one frame;
## - the five teleports land within 1 cm of their targets, computed here in float64 from the track's own line;
## - the log has every segment and the whole route in T-237's format, checked against the route's thresholds.
## The frames are stepped by hand ([method XrRoute.set_manual]): each step advances the route and the rig, and feeds the monitor one
## synthetic sample, as a frame would.

const _ROUTE := "res://addons/coypu_xr/route/vr_route_scenario1.json"
const _LOG_DIR := "user://test_xr_route"
const _DT := 1.0 / 90.0
## The synthetic track: straight along -Z, station 0 at z = +3600 m, so station 17 550 m lies 13 950 m from the base point.
const _STATION_END := 17600.0
const _Z_AT_ZERO := 3600.0
const _RUN_S := 1200.0
const _TRAINSET_ID := "route-test"
const _LANDING_TOLERANCE_M := 0.01
const _SPEC := {
	"name": "Route car",
	"length_m": 20.0,
	"width_m": 2.9,
	"height_m": 4.0,
	"floor_height_m": 1.1,
	"bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5,
	"wheel_diameter_m": 0.9,
	"mesh": null,
	"color": "#a0a0a0",
}
## A frame's sample well within the budget.
const _GOOD := {
	"gpu_ms": 6.0, "cpu_render_ms": 3.0, "cpu_main_ms": 2.5, "frame_ms": 11.1, "draw_calls": 1200.0, "primitives": 1500000.0,
	"video_mem_mb": 2500.0, "streaming_ms": 0.4,
}

var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _mock: MockXRInterface
var _table: AlignmentTable
var _trainset: TrainsetNode
var _playback: PlaybackController
var _route: XrRoute
var _shifts := 0


func before_test() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.shift_to(0.0, 0.0, 0.0)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(), Vector3(0.1, 1.65, 0.05)))
	_table = _straight_table()
	var dto := {"trainset_id": _TRAINSET_ID, "cars": [_SPEC.duplicate()]}
	# The playback poses the consist from the Session's copy of the trainset, as a fetched one is cached.
	Session._trainsets[_TRAINSET_ID] = dto
	_trainset = TrainsetNode.build(dto)
	_world.add_child(_trainset)
	_playback = PlaybackController.new()
	_world.add_child(_playback)
	_playback.bind(_table, _run_table(), _trainset, TimelineState.new())
	_session.bind_subject(_trainset, _playback, _table)
	_route = XrRoute.new()
	add_child(_route)
	_route.setup(_session, _playback)
	_route.set_manual(true)
	_route.set_log_dir(_LOG_DIR)
	_shifts = 0
	Origin.origin_shifted.connect(_count_shift)


func after_test() -> void:
	if Origin.origin_shifted.is_connected(_count_shift):
		Origin.origin_shifted.disconnect(_count_shift)
	if is_instance_valid(_session) and _session.is_in_vr():
		_session.leave()
	for node: Node in [_route, _session, _viewport]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Session._trainsets.erase(_TRAINSET_ID)
	Origin.bind_world(null)
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	_remove_logs()


func _count_shift(_delta: Vector3) -> void:
	_shifts += 1


func _straight_table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "route-test", "row_count": 2, "station_start": 0.0, "station_end": _STATION_END}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, _STATION_END]),
		"position": PackedVector3Array([Vector3(0.0, 0.0, _Z_AT_ZERO), Vector3(0.0, 0.0, _Z_AT_ZERO - _STATION_END)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]),
		"roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]),
		"cant_mm": PackedFloat32Array([0.0, 0.0]),
		"curvature": PackedFloat32Array([0.0, 0.0]),
		"gradient": PackedFloat32Array([0.0, 0.0]),
		"elevation": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


func _run_table() -> RunTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "route-test-run", "dt": _RUN_S, "row_count": 2, "duration_s": _RUN_S, "direction": 1}
	envelope.blobs = {"station": PackedFloat32Array([0.0, _STATION_END]), "speed": PackedFloat32Array([14.0, 14.0])}
	return RunTable.from_envelope(envelope)


func _route_file() -> Dictionary:
	var loaded := XrRoute.load_file(_ROUTE)
	assert_array(Array(loaded["errors"])).is_empty()
	return loaded["route"]


## Plays `route` to its end, a frame of [constant _DT] at a time: the route, then the rig, then the frame's sample (`sample_of(step)`
## gives it, [constant _GOOD] by default). Returns the started segments' kinds, in order.
func _play(route: Dictionary, sample_of: Callable = Callable()) -> Array[String]:
	var kinds: Array[String] = []
	_route.segment_started.connect(func(_index: int, kind: String) -> void: kinds.append(kind))
	assert_bool(_route.play(route)).is_true()
	var step := 0
	var limit := int((_planned_s(route) + float(route.get("warmup_s", 0.0))) / _DT) + 10
	while _route.is_playing() and step < limit:
		_route.advance(_DT)
		_session.rig().advance(_DT)
		var monitor := _session.monitor()
		if monitor.is_running():
			monitor.record(sample_of.call(step) if sample_of.is_valid() else _GOOD)
		step += 1
	assert_bool(_route.is_playing()).override_failure_message("the route did not end within its planned time").is_false()
	return kinds


func _planned_s(route: Dictionary) -> float:
	var total := 0.0
	for segment: Dictionary in route["segments"]:
		total += float(segment["duration_s"])
	return total


func _read_log(path: String) -> Dictionary:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if parsed is Dictionary else {}


func _remove_logs() -> void:
	var dir := DirAccess.open(_LOG_DIR)
	if dir == null:
		return
	for name in dir.get_files():
		dir.remove(name)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_LOG_DIR))


## The route file (contract 1): its project named portably, the three segments in order with the route's numbers, and the budget of
## ADR 0026 §5 as its thresholds.
func test_the_route_file_has_its_three_segments_and_the_budget() -> void:
	var route := _route_file()
	assert_str(String(route["project"])).starts_with("${COYPU_DATA}/")
	var kinds: Array[String] = []
	var durations := []
	for segment: Dictionary in route["segments"]:
		kinds.append(String(segment["kind"]))
		durations.append(float(segment["duration_s"]))
	assert_array(kinds).is_equal(XrRoute.KINDS)
	assert_array(durations).is_equal([120.0, 60.0, 30.0])
	var cab: Dictionary = route["segments"][0]
	assert_float(float(cab["rate"])).is_equal(1.0)
	var walk: Dictionary = route["segments"][1]
	assert_int((walk["teleports"] as Array).size()).is_equal(5)
	var turns: Dictionary = walk["snap_turns"]
	assert_float(float(turns["count"]) * float(turns["deg"])).is_equal_approx(360.0, 1e-9)
	var table: Dictionary = route["segments"][2]
	assert_float(float(table["denominator"])).is_equal(500.0)
	assert_float(float(table["yaw_sweep"]["deg"])).is_equal(90.0)
	var presets := []
	for preset: Dictionary in table["presets"]:
		presets.append(int(preset["denominator"]))
	assert_array(presets).is_equal([2000, 500])
	var thresholds: Dictionary = route["thresholds"]
	for series: String in FrameTimingMonitor.DEFAULT_BUDGETS_MS:
		assert_float(float(thresholds["%s_p99" % series])).is_equal_approx(float(FrameTimingMonitor.DEFAULT_BUDGETS_MS[series]), 1e-9)
	assert_float(float(thresholds["frame_ms_max"])).is_equal_approx(FrameTimingMonitor.LONG_FRAME_MS, 1e-9)
	assert_float(float(thresholds["draw_calls_max"])).is_equal(2500.0)
	assert_float(float(thresholds["primitives_max"])).is_equal(4000000.0)
	assert_float(float(thresholds["streaming_ms_p99"])).is_equal(2.0)
	# 5 GB of video memory, in MiB.
	assert_float(float(thresholds["video_mem_mb_max"])).is_less_equal(5.0e9 / 1048576.0)


## Acceptance 1: the segments run in order, each for its duration within one frame, after the warm-up, and the whole route for the
## sum of their durations.
func test_the_segments_run_in_order_for_their_durations_within_one_frame() -> void:
	var route := _route_file()
	var kinds := _play(route)
	assert_array(kinds).is_equal(XrRoute.KINDS)
	var log := _route.last_log()
	var segments: Array = log["segments"]
	assert_int(segments.size()).is_equal(3)
	var planned := 0.0
	for index in segments.size():
		var played := float(segments[index]["played_s"])
		var duration := float(route["segments"][index]["duration_s"])
		assert_str(String(segments[index]["segment"])).is_equal(XrRoute.KINDS[index])
		assert_float(played).override_failure_message("segment %d played %.6f s of %.1f" % [index, played, duration]) \
				.is_greater_equal(duration - 1e-6)
		assert_float(played).is_less(duration + _DT)
		assert_int(int(segments[index]["frames"])).is_between(int(duration / _DT) - 1, int(duration / _DT) + 1)
		planned += duration
	assert_float(float(log["total"]["played_s"])).is_between(planned - 1e-6, planned + 3.0 * _DT)
	# The cab rode from the route's start time at rate 1, and was paused at its end.
	var cab: Dictionary = segments[0]
	assert_float(float(cab["events"][0]["time_s"])).is_equal_approx(float(route["segments"][0]["start_time_s"]), 1e-6)
	assert_bool(_playback.is_playing()).is_false()
	assert_float(_playback.rate()).is_equal(1.0)
	# The table-top: the 90° sweep, then the presets 2 000 and 500, through the panel's scale buttons.
	var table_events: Array = segments[2]["events"]
	var presets := []
	for event: Dictionary in table_events:
		if String(event["event"]) == "yaw_sweep":
			assert_float(float(event["deg"])).is_equal_approx(90.0, 1e-6)
		if String(event["event"]) == "preset":
			presets.append(float(event["denominator"]))
	assert_array(presets).is_equal([2000.0, 500.0])


## Acceptance 1: the five teleports land within 1 cm of their targets: the point `offset_m` to the right of the straight track at
## `station_m`, computed here in float64 (the track runs along -Z, so its right is +X). The far one is about 14 km from the base point,
## and the render origin followed the head out there. The snap turns turned the rig a whole turn back to its yaw.
func test_the_teleports_land_within_1_cm_of_their_targets() -> void:
	Origin.auto_shift = true
	var route := _route_file()
	_play(route)
	var walk: Dictionary = _route.last_log()["segments"][1]
	var landed: Array[Dictionary] = []
	var turned := {}
	for event: Dictionary in walk["events"]:
		if String(event["event"]) == "teleport":
			landed.append(event)
		elif String(event["event"]) == "snap_turns":
			turned = event
	var wanted: Array = route["segments"][1]["teleports"]
	assert_int(landed.size()).is_equal(wanted.size())
	var farthest := 0.0
	for index in landed.size():
		var station := float(wanted[index]["station_m"])
		var offset := float(wanted[index]["offset_m"])
		var truth := PackedFloat64Array([offset, 0.0, _Z_AT_ZERO - station])
		var floor_point := PackedFloat64Array(landed[index]["floor_point"])
		var error := Vector3(floor_point[0] - truth[0], floor_point[1] - truth[1], floor_point[2] - truth[2]).length()
		assert_bool(bool(landed[index]["landed"])).is_true()
		assert_float(error).override_failure_message("teleport %d at %.0f m landed %.4f m off" % [index, station, error]) \
				.is_less(_LANDING_TOLERANCE_M)
		farthest = maxf(farthest, Vector2(truth[0], truth[2]).length())
	assert_float(farthest).is_between(13000.0, 15000.0)
	assert_int(_shifts).is_greater(0)
	assert_float(absf(float(turned["yaw_change_deg"]))).is_less(1e-6)
	assert_float(float(turned["count"]) * float(turned["deg"])).is_equal_approx(360.0, 1e-9)


## Acceptance 1: one log, written once, with every segment and the whole route, each with every field of T-237's summary; the
## thresholds are checked against the whole route.
func test_the_log_has_every_segment_and_the_total_in_the_monitors_format() -> void:
	var route := _route_file()
	_play(route)
	var log := _route.last_log()
	var path := String(log["path"])
	assert_str(path).is_not_empty()
	var written := _read_log(path)
	assert_str(String(written["format"])).is_equal(XrRoute.LOG_FORMAT)
	assert_str(String(written["project"])).is_equal(String(route["project"]))
	var monitor_keys := _session.monitor().summary().keys()
	for part: Dictionary in (written["segments"] as Array) + [written["total"]]:
		for key: Variant in monitor_keys:
			assert_bool(part.has(key)).override_failure_message("a part lacks %s" % key).is_true()
		for series in FrameTimingMonitor.SERIES:
			for stat in XrRoute.STATS:
				assert_bool((part["series"][series] as Dictionary).has(stat)).is_true()
	var frames := 0
	for part: Dictionary in written["segments"]:
		frames += int(part["frames"])
	assert_int(int(written["total"]["frames"])).is_equal(frames)
	var names := []
	for item: Dictionary in written["checks"]:
		names.append(String(item["name"]))
		assert_bool(bool(item["passed"])).is_true()
	assert_array(names).contains_exactly((route["thresholds"] as Dictionary).keys())
	assert_bool(bool(written["passed"])).is_true()
	assert_dict(written["frame_cap"] as Dictionary).contains_keys(["max_fps", "vsync"])
	assert_bool(written.has("longest_frames") and written.has("compilations")).is_true()
	assert_float(float(written["refresh"]["rate_hz"])).is_equal(MockXRInterface.REFRESH_HZ)
	# Only the route's log is written: the monitor leaves the writing to it.
	assert_int(DirAccess.get_files_at(_LOG_DIR).size()).is_equal(1)


## A threshold missed by the whole route fails its check and the route; the others still pass.
func test_a_missed_threshold_fails_its_check() -> void:
	var short := _short_route()
	# One frame in fifty over the GPU budget: 2 % of the frames, so the p99 is over it; the draw calls stay within theirs.
	_play(short, func(step: int) -> Dictionary:
		var sample := _GOOD.duplicate()
		if step % 50 == 0:
			sample["gpu_ms"] = 12.0
		return sample)
	var checks := {}
	for item: Dictionary in _route.last_log()["checks"]:
		checks[String(item["name"])] = item
	assert_bool(bool(checks["gpu_ms_p99"]["passed"])).is_false()
	assert_float(float(checks["gpu_ms_p99"]["value"])).is_equal(12.0)
	assert_bool(bool(checks["draw_calls_max"]["passed"])).is_true()
	assert_bool(bool(_route.last_log()["passed"])).is_false()
	assert_int(int(_route.last_log()["total"]["frames_over_budget_by_series"]["gpu_ms"])).is_greater(0)


## A short route with the file's thresholds: a second of each kind, no warm-up.
func _short_route() -> Dictionary:
	var route := _route_file()
	route["warmup_s"] = 0.0
	route["segments"] = [
		{"kind": "cab", "duration_s": 1.0, "start_time_s": 100.0, "rate": 1.0},
		{"kind": "walk", "duration_s": 1.0, "teleports": [{"at_s": 0.5, "station_m": 1500.0, "offset_m": -4.0}]},
		{"kind": "table", "duration_s": 1.0, "denominator": 500.0},
	]
	var parsed := XrRoute.parse(route)
	assert_array(Array(parsed["errors"])).is_empty()
	return parsed["route"]


## The route is checked before it plays: a local path, an unknown kind or threshold, and a teleport outside its segment are refused.
func test_a_route_with_a_local_path_or_unknown_parts_is_refused() -> void:
	var route := _route_file()
	route["project"] = "/projects/plan.coypub"
	assert_str(" ".join(XrRoute.parse(route)["errors"])).contains("project")
	route = _route_file()
	route["segments"][0]["kind"] = "fly"
	assert_str(" ".join(XrRoute.parse(route)["errors"])).contains("kind")
	route = _route_file()
	route["thresholds"]["gpu_ms_p42"] = 1.0
	assert_str(" ".join(XrRoute.parse(route)["errors"])).contains("gpu_ms_p42")
	route = _route_file()
	route["segments"][1]["teleports"][0]["at_s"] = 61.0
	assert_str(" ".join(XrRoute.parse(route)["errors"])).contains("teleport")
	assert_array(Array(XrRoute.parse("not a route")["errors"])).is_not_empty()


func test_the_project_path_is_expanded_from_its_variable() -> void:
	assert_bool(XrRoute.project_is_portable("${COYPU_DATA}/Scenarios/scenario_1/scenario_1.coypub")).is_true()
	assert_bool(XrRoute.project_is_portable("res://route.coypub")).is_true()
	assert_bool(XrRoute.project_is_portable("/projects/plan.coypub")).is_false()
	assert_str(XrRoute.expand("${COYPU_DATA}/Scenarios/s.coypub", {"COYPU_DATA": "/data/folder/"})).is_equal("/data/folder/Scenarios/s.coypub")
	assert_array(XrRoute.threshold_parts("cpu_render_ms_p99")).is_equal(["cpu_render_ms", "p99"])
	assert_array(XrRoute.threshold_parts("frames_p99")).is_empty()

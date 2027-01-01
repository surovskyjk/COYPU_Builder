extends GdUnitTestSuite
## The cant deficiency of a train from end to end (T-328): a track with cant of its own is imported, a run goes over it along the chainage and one against
## it, and the figures of the map's card have the cant taken off in its left and in its right curve.

const TRACK := "res://tests/fixtures/cant_curves.xml"
const LENGTH_M := 1640.0
const SPEED_MS := 20.0  # 72 km/h
## The middle of each curve: its station, its turn along the chainage, its radius and its cant.
const CURVES: Array[Array] = [[505.0, 1, 300.0, 100.0], [1150.0, -1, 400.0, 60.0]]

var _ready_s := IpcProcessSupervisor.startup_timeout_sec()


func before() -> void:
	Backend.start()
	var started := Time.get_ticks_msec()
	while Backend.state() != Backend.State.READY and Time.get_ticks_msec() - started < _ready_s * 1000.0:
		await get_tree().process_frame


func after() -> void:
	Session._drop_project_caches()
	Backend.shutdown()


func _run_file(direction: int) -> String:
	var path := "user://t328_run_%d.csv" % direction
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string("stationM,timeS,speedMs,accelMs2,forceTracKN,forceBrakeKN,forceResKN\n")
	for step in 83:
		var station := step * SPEED_MS if direction > 0 else LENGTH_M - step * SPEED_MS
		file.store_string("%.1f,%d,%.1f,0.0,,,\n" % [station, step, SPEED_MS])
	file.close()
	return ProjectSettings.globalize_path(path)


## The track's table once the project keeps it, or null. The notice of the import can come while the table is on its way: that answer is not kept,
## and the figures would have no track (the app asks again after [constant DrivenLine.ASK_AFTER_MS]).
func _kept_table(id: String) -> AlignmentTable:
	var started := Time.get_ticks_msec()
	while Session.alignment_table(id) == null and Time.get_ticks_msec() - started < _ready_s * 1000.0:
		await Session.fetch_alignment_table(id)
		await get_tree().process_frame
	return Session.alignment_table(id)


func test_the_cant_is_taken_off_in_both_turns_and_both_directions() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	assert_str((await Backend.request("project.new", {"crs": "EPSG:5514"})).type).is_equal("res")
	var imported := await Backend.request("import.landxml", {"path": ProjectSettings.globalize_path(TRACK)})
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	var id: String = imported.result["alignments"][0]["alignment_id"]
	var table := await _kept_table(id)
	assert_object(table).is_not_null()
	var model: NavModel = auto_free(NavModel.new())
	model.setup(func() -> Array: return [{"id": id, "name": "Line", "road": false, "table": table}], Callable(), Callable())
	var figures: LiveFigures = auto_free(LiveFigures.new())
	add_child(figures)
	figures.setup(model, func() -> NavPlace: return NavPlace.new())
	figures.permitted().set_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope: return null)
	for direction: int in [1, -1]:
		var read := await Backend.request("import.kinematics", {"path": _run_file(direction), "alignment_id": id})
		assert_str(read.type).append_failure_message(str(read.error)).is_equal("res")
		var run := await Session.fetch_run_table(read.result["runs"][0]["run_id"])
		assert_int(run.direction()).is_equal(direction)
		var playback: PlaybackController = auto_free(PlaybackController.new())
		playback.bind(table, run, auto_free(TrainsetNode.build({"trainset_id": "t", "cars": [], "length_m": 20.0})), TimelineState.new())
		for curve: Array in CURVES:
			playback.seek_station(curve[0])
			var now := figures.of_train(playback)
			var what := "at %s, direction %d" % [curve[0], direction]
			assert_int(now.turn).append_failure_message(what).is_equal(int(curve[1]) * direction)
			assert_float(now.cant_mm).append_failure_message(what).is_equal_approx(curve[3], 0.1)
			assert_bool(is_finite(now.deficiency_mm)).append_failure_message(what).is_true()
			assert_float(now.deficiency_mm).append_failure_message(what).is_equal_approx(11.8 * 72.0 * 72.0 / float(curve[2]) - float(curve[3]), 0.1)
			assert_str(FigureText.caption(FigureText.DEFICIENCY, now)).is_equal("Cant deficiency")
			assert_str(FigureText.caption(FigureText.CANT, now)).is_equal("Cant")

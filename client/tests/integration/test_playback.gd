extends GdUnitTestSuite
## Live backend integration test for playback (T-123): `import.coypu` on the Kralupy fixture -> fetch the
## resulting run's alignment/run tables and trainset -> build a real [TrainsetNode] -> bind a
## [PlaybackController] to a [TimelineState] -> play. Drives the real `Backend`/`Session` autoloads
## directly (same convention as `test_run_import.gd`/`test_track_corridor.gd`), since `Session`'s
## coroutines call `Backend.request` internally rather than a test-owned `BackendFixture`.
##
## Tests run in declaration order and share the trainset/controller built in the first test (same
## convention as the other integration suites). `after()` always calls `Backend.shutdown()` and frees the
## nodes this suite added to the tree, even when a test above failed or timed out, so it cannot leak a
## backend process or a dangling [PlaybackController] still ticking `_process`.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
## Integration 7: how long the second run's trainset may take to reach the session after the scene is ready.
const _TRAINSET_TIMEOUT_SEC := 5.0
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MAIN_SCENE_PATH := "res://scene/main.tscn"

const _VEHICLE_NAME := "DMU BR 650 (CD 840)"
const _UNLISTED_VEHICLE_NAME := "Unlisted test vehicle"
## How long a runs change that should not retry a refused run is watched before the test asserts that it did not (T-146 D review F1).
const _NO_RETRY_WAIT_SEC := 1.0

var _trainset_node: TrainsetNode
var _playback: PlaybackController
var _timeline: TimelineState
var _temp_dirs: Array[String] = []


func before() -> void:
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	_restore_window()
	if _playback != null:
		_playback.unbind()
		_playback.queue_free()
	if _trainset_node != null:
		_trainset_node.queue_free()
	Backend.shutdown()
	for dir in _temp_dirs:
		for file in DirAccess.get_files_at(dir):
			DirAccess.remove_absolute(dir.path_join(file))
		DirAccess.remove_absolute(dir)


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while Backend.state() != target and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == target


func _require_ready() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return false
	return true


func test_import_run_and_build_wires_a_bound_playback_controller() -> void:
	if not _require_ready():
		return

	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")

	var fixture_path := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	var imported := await Session.import_coypu(fixture_path)
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return

	var runs := Session.runs()
	assert_int(runs.size()).is_greater(0)
	if runs.is_empty():
		return
	var run_summary: Dictionary = runs[0]
	var alignment_id: String = run_summary.get("alignment_id", "")
	var run_id: String = run_summary.get("run_id", "")
	var trainset_id: String = run_summary.get("trainset_id", "")
	assert_str(trainset_id).append_failure_message(
		"import.coypu should attach a trainset to the run (handle_import_coypu's _trainset_for_vehicle)"
	).is_not_empty()

	var table := await Session.fetch_alignment_table(alignment_id)
	assert_that(table).is_not_null()
	var run := await Session.fetch_run_table(run_id)
	assert_that(run).is_not_null()
	var trainset_dto: Variant = await Session.fetch_trainset(trainset_id)
	assert_that(trainset_dto).is_not_null()
	if table == null or run == null or trainset_dto == null:
		return

	_trainset_node = TrainsetNode.build(trainset_dto as Dictionary)
	get_tree().root.add_child(_trainset_node)
	assert_int(_trainset_node.car_count()).is_greater(0)

	_timeline = TimelineState.new()
	_playback = PlaybackController.new()
	get_tree().root.add_child(_playback)
	_playback.bind(table, run, _trainset_node, _timeline)

	# task_123 AC9 / "start paused": bind() must not itself start playback.
	assert_bool(_timeline.is_playing()).is_false()
	assert_float(_timeline.duration()).append_failure_message(
		"bind() should set the timeline's duration from the run table"
	).is_equal_approx(run.duration(), 1e-6)


func test_playing_advances_lead_station_and_poses_the_consist_with_finite_transforms() -> void:
	if not _require_ready():
		return
	if _playback == null:
		fail("no bound controller -- see the wiring test above")
		return

	_timeline.play()
	for _i in 30:
		await get_tree().process_frame

	assert_bool(_timeline.is_playing()).is_true()
	assert_float(_timeline.time()).append_failure_message(
		"30 processed frames while playing should have advanced the timeline"
	).is_greater(0.0)
	assert_float(_playback.lead_station()).append_failure_message(
		"lead_station() should track the run table's station_at(timeline.time())"
	).is_greater(0.0)
	assert_bool(is_finite(_playback.current_speed())).is_true()

	for i in _trainset_node.car_count():
		var car := _trainset_node.car(i)
		assert_bool(_is_finite_v3(car.body().transform.origin)).append_failure_message(
			"car %d body transform is not finite after playback" % i
		).is_true()
		assert_bool(_is_finite_v3(car.bogie_front().transform.origin)).is_true()
		assert_bool(_is_finite_v3(car.bogie_rear().transform.origin)).is_true()

	_timeline.pause()


## task_123 AC4 / F7: the run's last station overshoots the alignment end, so seeking to the run's final
## second must still leave every transform finite rather than producing NaNs off the end of the table.
func test_seeking_to_the_end_of_the_run_keeps_every_transform_finite() -> void:
	if not _require_ready():
		return
	if _playback == null:
		fail("no bound controller -- see the wiring test above")
		return

	_timeline.seek(_timeline.duration())
	await get_tree().process_frame

	for i in _trainset_node.car_count():
		var car := _trainset_node.car(i)
		assert_bool(_is_finite_v3(car.body().transform.origin)).append_failure_message(
			"car %d body transform is not finite at the end of the run" % i
		).is_true()


func _is_finite_v3(v: Vector3) -> bool:
	return is_finite(v.x) and is_finite(v.y) and is_finite(v.z)


## T-141 acceptance 6: the main scene binds the timeline bar to the playback once it is ready. `next_stop` puts the lead on the first
## stop, and a scrub on the bar moves the trainset. The scene is the real `main.tscn`, so the shell, the bar and the wiring are all live.
func test_the_timeline_bar_is_bound_after_scene_ready_and_the_transport_moves_the_trainset() -> void:
	if not _require_ready():
		return
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")

	var main := (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(main)
	auto_free(main)

	var fixture_path := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	var imported := await Session.import_coypu(fixture_path)
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return

	var elapsed := 0.0
	while not main.is_scene_ready() and elapsed < _READY_TIMEOUT_SEC * 4.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	assert_bool(main.is_scene_ready()).append_failure_message("the scene never became ready").is_true()
	if not main.is_scene_ready():
		return

	var bar: TimelineBar = main.shell().timeline_bar()
	var controller: PlaybackController = main.playback()
	assert_that(controller).is_not_null()
	if controller == null:
		return
	assert_bool(bar.has_run()).is_true()
	assert_bool(bar.controls_enabled()).is_true()
	assert_bool(controller.is_bound()).is_true()

	var stops := controller.stop_times()
	assert_int(stops.size()).is_greater(0)
	if stops.is_empty():
		return
	# Review decision 3 (T-141): each entry's arrival is the StopDTO's own wire arrival, not a value derived from the station.
	for entry: Dictionary in stops:
		var wire: Variant = (entry["stop"] as Dictionary).get("arrive_s")
		assert_bool(wire is float).append_failure_message("%s carries no wire arrival" % str(entry["stop"])).is_true()
		if wire is float:
			assert_float(float(entry["arrive_s"])).append_failure_message("the arrival is not the wire's").is_equal_approx(float(wire), 1e-9)
	controller.seek(0.0)
	controller.next_stop()
	var first_station := float((stops[0]["stop"] as Dictionary)["station_m"])
	assert_float(controller.lead_station()).append_failure_message(
		"next_stop should put the lead on the first stop's station (%.3f m)" % first_station
	).is_equal_approx(first_station, 1.0)
	# Review decision 9 (T-149): the baked stop times are the backend's, so next_stop lands on the arrival, not on the departure.
	var first_arrive := float(stops[0]["arrive_s"])
	var first_depart := float(stops[0]["depart_s"])
	assert_float(controller.time()).append_failure_message("next_stop should land on arrive_s, not on the departure").is_equal_approx(
		first_arrive, 1e-4
	)
	assert_bool(first_depart > first_arrive).append_failure_message("the first stop has a dwell").is_true()

	# Review decision 9: halfway through the first dwell the lead is at the stop, within 1 cm, and the speed is zero.
	var first_dwell := float((stops[0]["stop"] as Dictionary)["dwell_s"])
	controller.seek(first_arrive + first_dwell * 0.5)
	assert_float(absf(controller.lead_station() - first_station)).append_failure_message(
		"during the first dwell the lead is %.4f m from the stop" % absf(controller.lead_station() - first_station)
	).is_less_equal(0.01)
	assert_float(controller.current_speed()).append_failure_message("the train stands in its dwell").is_equal_approx(0.0, 1e-6)

	var trainset: TrainsetNode = null
	for child: Node in main.world_node().get_children():
		if child is TrainsetNode:
			trainset = child
	assert_that(trainset).is_not_null()
	if trainset == null:
		return

	# Let the bar lay out, so that its scrub row has its width.
	for _frame in 3:
		await get_tree().process_frame
	var scrub := bar.scrub()
	assert_float(scrub.size.x).is_greater(100.0)
	controller.pause()
	var origin_before := trainset.car(0).body().transform.origin
	var lead_before := controller.lead_station()
	var target := controller.duration() * 0.5
	scrub.begin_drag_at(scrub.x_for_time(target))
	scrub.end_drag()
	await get_tree().process_frame
	assert_float(controller.time()).is_equal_approx(target, 0.05)
	assert_float(absf(controller.lead_station() - lead_before)).append_failure_message("the scrub did not move the lead").is_greater(1.0)
	assert_bool(trainset.car(0).body().transform.origin.is_equal_approx(origin_before)).append_failure_message(
		"a scrub seek did not move the trainset"
	).is_false()

	# T-310: the ribbon's Livery menu serves the bound train. A choice paints it through the backend, and an undo paints it back.
	var menu := main.shell().ribbon().added_group(Ribbon.RUNS_GROUP) as LiveryMenu
	assert_bool(menu.disabled).append_failure_message("a train is bound, so its livery can be chosen").is_false()
	var node: TrainsetNode = main.get("_trainset_node")
	var usual := _livery_of(node)
	await menu.choose(VehicleLivery.SLATS + 1)
	assert_str(menu.worn()).is_equal("slats")
	assert_int(_livery_of(node)).is_equal(VehicleLivery.SLATS)
	assert_bool(await Session.undo()).is_true()
	elapsed = 0.0
	while _livery_of(node) != usual and elapsed < _TRAINSET_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	assert_int(_livery_of(node)).append_failure_message("an undo takes the livery back").is_equal(usual)
	assert_str(menu.worn()).is_equal("")


func _livery_of(train: TrainsetNode) -> int:
	return roundi((train.car(0).body().get_instance_shader_parameter(&"livery") as Vector4).y)


## T-146 D: the run picker, clicked and chosen with real input, rebinds the playback to the run at 0, with the readout and the stop
## markers following. A reloaded scene (a project switch starts one) starts again at the first run.
func test_the_run_picker_rebinds_the_playback_at_zero_and_a_reload_starts_at_the_first_run() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	var controller: PlaybackController = main.playback()
	assert_str(controller.run_table().run_id()).is_equal(String(listed[0]["run_id"]))
	assert_bool(bar.run_picker().disabled).append_failure_message("two runs: the picker is enabled").is_false()
	var second_trainset: Dictionary = await _await_trainset(String(listed[1]["trainset_id"]))
	if second_trainset.is_empty():
		return
	assert_str(bar.run_picker().get_popup().get_item_tooltip(1)).append_failure_message("the second run's tooltip names no trainset").is_equal(
		String(second_trainset.get("name", "")).strip_edges()
	)

	controller.seek(controller.duration() * 0.5)
	assert_float(controller.time()).is_greater(0.0)
	await _choose_second_run(bar)
	assert_bool(await _await_run(main, String(listed[1]["run_id"]))).append_failure_message("the choice did not rebind the playback").is_true()
	assert_int(bar.run_picker().selected).is_equal(1)
	assert_float(controller.time()).append_failure_message("the choice did not put the clock at 0").is_equal(0.0)
	assert_bool(controller.is_playing()).is_false()
	assert_str(controller.trainset_name()).is_equal(String((Session.trainset(String(listed[1]["trainset_id"])) as Dictionary).get("name", "")).strip_edges())
	var second_stops := await _run_stop_count(String(listed[1]["run_id"]))
	assert_int(controller.stop_times().size()).is_equal(second_stops)
	assert_int(bar.scrub().stop_count()).append_failure_message("the stop markers are not the new run's").is_equal(second_stops)
	assert_bool(bar.time_label().text.begins_with("0:00")).append_failure_message(bar.time_label().text).is_true()
	await get_tree().process_frame
	assert_int(_trainset_nodes(main)).append_failure_message("the previous run's consist is still in the world").is_equal(1)

	main.queue_free()
	await get_tree().process_frame
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": []})
	var reloaded = _instantiate_main()
	assert_bool(await _await_run(reloaded, String(listed[0]["run_id"]))).append_failure_message("a reloaded scene did not start at the first run").is_true()
	var front: float = reloaded.playback().lead_station() - reloaded.playback().run_table().station_at(0.0)
	assert_float(absf(front)).append_failure_message("the first view has the whole train on the track (T-299)").is_less(200.0)
	_restore_window()


## T-146 D: a chosen run that is no longer listed falls back to the first run.
func test_a_chosen_run_that_disappears_falls_back_to_the_first_run() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	await _choose_second_run(bar)
	assert_bool(await _await_run(main, String(listed[1]["run_id"]))).is_true()

	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": [listed[0]]})
	assert_bool(await _await_run(main, String(listed[0]["run_id"]))).append_failure_message("the first run did not come back").is_true()
	assert_int(bar.run_picker().item_count).is_equal(1)
	assert_bool(bar.run_picker().disabled).is_true()
	_restore_window()


## A project with the Kralupy `.coypu` fixture's two runs, and a main scene that has shown them. The window is 1600 by 900, so the picker
## is on the screen; [method _restore_window] puts the window back.
func _open_main_with_two_runs() -> Variant:
	return await _open_main_with(ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH))


## A project imported from the `.coypu` at `coypu_path`, with two runs, and a main scene that has shown them (see [method _open_main_with_two_runs]).
func _open_main_with(coypu_path: String) -> Variant:
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	_previous_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	var main = _instantiate_main()
	var imported := await Session.import_coypu(coypu_path)
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return null
	var elapsed := 0.0
	while not main.is_scene_ready() and elapsed < _READY_TIMEOUT_SEC * 4.0:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	assert_bool(main.is_scene_ready()).append_failure_message("the scene never became ready").is_true()
	assert_int(Session.runs().size()).is_equal(2)
	return main if main.is_scene_ready() and Session.runs().size() == 2 else null


func _instantiate_main() -> Variant:
	var main := (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(main)
	auto_free(main)
	return main


var _previous_window := Vector2i.ZERO


func _restore_window() -> void:
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
		_previous_window = Vector2i.ZERO


## A left click at the global point `at`, pushed through the viewport as the platform delivers it.
func _click_at(at: Vector2) -> void:
	for pressed in [true, false]:
		var click := InputEventMouseButton.new()
		click.button_index = MOUSE_BUTTON_LEFT
		click.pressed = pressed
		click.position = at
		click.global_position = at
		get_viewport().push_input(click)


## Opens the picker with a click and chooses its second item with a click on the open list.
func _choose_second_run(bar: TimelineBar) -> void:
	await _choose_run(bar, 1)


## Opens the run's choices and their picker with a click each, and chooses item `index` with a click on the open list. The list's items share its height, so the click
## lands on the middle of the item.
func _choose_run(bar: TimelineBar, index: int) -> void:
	var picker := bar.run_picker()
	if not bar.options_popup().visible:
		_click_at(bar.options_button().get_global_rect().get_center())
		for _frame in 3:
			await get_tree().process_frame
	_click_at(Vector2(bar.options_popup().position) + picker.get_global_rect().get_center())
	for _frame in 3:
		await get_tree().process_frame
	assert_bool(picker.get_popup().visible).append_failure_message("a click did not open the picker").is_true()
	var popup := picker.get_popup()
	var fraction := (index + 0.5) / float(picker.item_count)
	_click_at(Vector2(popup.position) + Vector2(popup.size) * Vector2(0.5, fraction))
	for _frame in 2:
		await get_tree().process_frame


## Waits until `main`'s status bar says a sentence that starts with `prefix`, or the timeout passes.
func _await_status(main: Variant, prefix: String) -> bool:
	var elapsed := 0.0
	while not String(main.shell().status_message_text()).begins_with(prefix):
		if elapsed >= _READY_TIMEOUT_SEC:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return true


## Waits until `refusals` holds `count` entries, or the timeout passes (T-146 D review F1).
func _await_count(refusals: Array[String], count: int) -> bool:
	var elapsed := 0.0
	while refusals.size() < count:
		if elapsed >= _READY_TIMEOUT_SEC:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return true


## Integration 7: the scene is ready before the second run's trainset is in the session's cache; it arrives a few frames later. Waits
## for it at most `_TRAINSET_TIMEOUT_SEC` and fails with its id when it never arrives (an empty dictionary).
func _await_trainset(trainset_id: String) -> Dictionary:
	var started := Time.get_ticks_msec()
	while Session.trainset(trainset_id) == null and Time.get_ticks_msec() - started < int(_TRAINSET_TIMEOUT_SEC * 1000.0):
		await get_tree().process_frame
	var found: Variant = Session.trainset(trainset_id)
	if found == null:
		fail("the trainset '%s' of the second run never reached the session within %.0f s" % [trainset_id, _TRAINSET_TIMEOUT_SEC])
		return {}
	return found as Dictionary


## Waits until `main`'s playback is bound to `run_id`, or the timeout passes.
func _await_run(main: Variant, run_id: String) -> bool:
	var elapsed := 0.0
	while _bound_run_id(main) != run_id:
		if elapsed >= _READY_TIMEOUT_SEC:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return true


func _bound_run_id(main: Variant) -> String:
	var controller: PlaybackController = main.playback()
	if controller == null or controller.run_table() == null:
		return ""
	return controller.run_table().run_id()


func _run_stop_count(run_id: String) -> int:
	var run := await Session.fetch_run_table(run_id)
	return run.stop_times().size() if run != null else -1


func _trainset_nodes(main: Variant) -> int:
	var count := 0
	for child: Node in main.world_node().get_children():
		if child is TrainsetNode:
			count += 1
	return count


## T-146 D: a project that is replaced without a reload drops the choice: the new project starts at its first run.
func test_a_new_project_starts_at_its_first_run_and_drops_the_choice() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	await _choose_second_run(bar)
	assert_bool(await _await_run(main, String(listed[1]["run_id"]))).is_true()

	Session.set_project_info({"project_id": "pick_replaced_project", "epoch": 1})
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": listed.duplicate()})
	assert_bool(await _await_run(main, String(listed[0]["run_id"]))).append_failure_message("the replaced project did not start at its first run").is_true()
	_restore_window()


## T-146 D: a choice keeps the rate and the loop the user set. The clock still goes to 0, paused. A reloaded project starts them again.
func test_a_run_choice_keeps_the_rate_and_the_loop_and_a_reload_resets_them() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	var controller: PlaybackController = main.playback()
	controller.set_rate(4.0)
	controller.set_loop(true)
	await _choose_second_run(bar)
	assert_bool(await _await_run(main, String(listed[1]["run_id"]))).append_failure_message("the choice did not rebind the playback").is_true()
	assert_float(controller.rate()).append_failure_message("the choice reset the rate").is_equal(4.0)
	assert_bool(controller.loops()).append_failure_message("the choice reset the loop").is_true()
	assert_bool(bar.loop_button().button_pressed).is_true()
	assert_int(bar.rate_menu().selected).is_equal(PlaybackController.RATES.find(4.0))
	assert_float(controller.time()).is_equal(0.0)
	assert_bool(controller.is_playing()).is_false()

	main.queue_free()
	await get_tree().process_frame
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": []})
	var reloaded = _instantiate_main()
	assert_bool(await _await_run(reloaded, String(listed[0]["run_id"]))).is_true()
	assert_float(reloaded.playback().rate()).append_failure_message("a reload kept the rate").is_equal(1.0)
	assert_bool(reloaded.playback().loops()).append_failure_message("a reload kept the loop").is_false()
	_restore_window()


## T-146 D: a run the playback cannot load leaves the playback on the run it has, puts the picker back on that run, and says why on the
## status bar. The run here has no trainset the backend knows, so its fetch fails.
func test_a_run_that_cannot_be_loaded_keeps_the_bound_run_and_says_why() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	var broken := {
		"run_id": "pick_missing_run_for_test",
		"name": "Broken run",
		"alignment_id": listed[0]["alignment_id"],
		"trainset_id": listed[0]["trainset_id"],
	}
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": [listed[0], listed[1], broken]})
	for _frame in 2:
		await get_tree().process_frame
	assert_int(bar.run_picker().item_count).is_equal(3)
	var before: float = main.playback().time()  # the first view has the whole train on the track (T-299)
	await _choose_run(bar, 2)
	assert_bool(await _await_status(main, "The run could not be loaded: ")).append_failure_message("no status line says why").is_true()
	assert_str(String(main.shell().status_message_text())).append_failure_message("the status line is not the backend's reason").is_equal(
		"The run could not be loaded: unknown run_id 'pick_missing_run_for_test'"
	)
	assert_str(_bound_run_id(main)).append_failure_message("the playback left the run it had").is_equal(String(listed[0]["run_id"]))
	assert_int(bar.run_picker().selected).append_failure_message("the picker did not go back to the bound run").is_equal(0)
	assert_float(main.playback().time()).is_equal(before)
	_restore_window()


## T-146 D: a runs change that still lists the chosen run keeps the playback on it.
func test_a_runs_refresh_that_keeps_the_chosen_run_keeps_it() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	await _choose_second_run(bar)
	assert_bool(await _await_run(main, String(listed[1]["run_id"]))).is_true()

	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": listed.duplicate()})
	for _frame in 4:
		await get_tree().process_frame
	assert_str(_bound_run_id(main)).append_failure_message("a refresh dropped the choice").is_equal(String(listed[1]["run_id"]))
	assert_int(bar.run_picker().selected).is_equal(1)
	_restore_window()


## T-146 D review F1: a project whose first run names no trainset binds the first run that can play, and lists both: the first disabled, with
## the reason as its tooltip. A click on the disabled item chooses nothing.
func test_a_first_run_that_cannot_play_does_not_hide_the_playable_one() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with(_coypu_with_unlisted_first_vehicle())
	if main == null:
		return
	# T-255: a vehicle no catalogue entry matches is a trainset of its own now, so its run plays; a run that names no trainset comes
	# from a runs list that has lost it, as here
	var listed := Session.runs().duplicate(true)
	assert_str(_run_field(listed[0], "trainset_id")).append_failure_message("the unlisted vehicle has no trainset").is_not_empty()
	assert_str(_run_field(listed[1], "trainset_id")).is_not_empty()
	listed[0]["trainset_id"] = null
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": listed})
	for _frame in 2:
		await get_tree().process_frame
	var bar: TimelineBar = main.shell().timeline_bar()
	assert_bool(await _await_run(main, String(listed[1]["run_id"]))).append_failure_message("the playable run is not bound").is_true()
	var picker := bar.run_picker()
	assert_int(picker.item_count).is_equal(2)
	assert_bool(picker.disabled).is_false()
	assert_bool(picker.get_popup().is_item_disabled(0)).append_failure_message("the run with no trainset is enabled").is_true()
	assert_str(picker.get_popup().get_item_tooltip(0)).is_equal("This run has no trainset.")
	assert_int(picker.selected).is_equal(1)
	var chosen: Array = []
	main.shell().run_chosen.connect(func(run_id: String) -> void: chosen.append(run_id))
	await _choose_run(bar, 0)
	assert_array(chosen).append_failure_message("the disabled run was chosen").is_empty()
	assert_str(_bound_run_id(main)).is_equal(String(listed[1]["run_id"]))
	_restore_window()


## T-146 D review F1: a run the playback refused is not tried again on a runs change that leaves its key as it was, so its status line is not
## repeated. A new trainset is a new key, and the run is tried again.
func test_a_refused_run_is_not_tried_again_until_its_summary_changes() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var refusals: Array[String] = []
	var count_refusal := func(text: String) -> void:
		if text.begins_with("The run could not be loaded: "):
			refusals.append(text)
	EventBus.status_message.connect(count_refusal)
	var broken := {
		"run_id": "pick_missing_run_for_test",
		"name": "Broken run",
		"alignment_id": listed[0]["alignment_id"],
		"trainset_id": listed[0]["trainset_id"],
	}
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": [broken]})
	assert_bool(await _await_count(refusals, 1)).append_failure_message("the first attempt did not refuse the run").is_true()

	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": [broken.duplicate()]})
	await get_tree().create_timer(_NO_RETRY_WAIT_SEC).timeout
	assert_int(refusals.size()).append_failure_message("a runs change that left the refused run as it was tried it again").is_equal(1)

	var moved := broken.duplicate()
	moved["trainset_id"] = listed[1]["trainset_id"]
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": [moved]})
	assert_bool(await _await_count(refusals, 2)).append_failure_message("a new trainset did not bring the run back").is_true()
	EventBus.status_message.disconnect(count_refusal)
	_restore_window()


## T-146 D review F1: a choice is always tried, even a run the playback refused before, so choosing it again says why again.
func test_choosing_a_refused_run_again_says_why_again() -> void:
	if not _require_ready():
		return
	var main = await _open_main_with_two_runs()
	if main == null:
		return
	var listed := Session.runs().duplicate()
	var bar: TimelineBar = main.shell().timeline_bar()
	var refusals: Array[String] = []
	var count_refusal := func(text: String) -> void:
		if text.begins_with("The run could not be loaded: "):
			refusals.append(text)
	EventBus.status_message.connect(count_refusal)
	var broken := {
		"run_id": "pick_missing_run_for_test",
		"name": "Broken run",
		"alignment_id": listed[0]["alignment_id"],
		"trainset_id": listed[0]["trainset_id"],
	}
	Session.set_import_coypu_result({"alignments": Session.alignments().duplicate(), "runs": [listed[0], listed[1], broken]})
	for _frame in 2:
		await get_tree().process_frame
	assert_int(bar.run_picker().item_count).is_equal(3)
	await _choose_run(bar, 2)
	assert_bool(await _await_count(refusals, 1)).append_failure_message("the first choice did not say why").is_true()
	await _choose_run(bar, 2)
	assert_bool(await _await_count(refusals, 2)).append_failure_message("the second choice of the same run was not tried").is_true()
	assert_str(_bound_run_id(main)).is_equal(String(listed[0]["run_id"]))
	EventBus.status_message.disconnect(count_refusal)
	_restore_window()


## A copy of the Kralupy `.coypu` whose first vehicle is in no catalogue (T-146 D review F1): its first run has no trainset, and its second run
## is unchanged. The copy is written to a temporary folder outside the repository, which [method after] removes; the fixture is only read.
func _coypu_with_unlisted_first_vehicle() -> String:
	var dir := OS.get_temp_dir().path_join("coypu_t146_d_%d" % Time.get_ticks_usec())
	DirAccess.make_dir_recursive_absolute(dir)
	_temp_dirs.append(dir)
	var reader := ZIPReader.new()
	assert_int(reader.open(ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH))).is_equal(OK)
	var target := dir.path_join("kralupy_unlisted_first_vehicle.coypu")
	var packer := ZIPPacker.new()
	assert_int(packer.open(target)).is_equal(OK)
	for file in reader.get_files():
		var data := reader.read_file(file)
		if file == "project.json":
			data = data.get_string_from_utf8().replace(_VEHICLE_NAME, _UNLISTED_VEHICLE_NAME).to_utf8_buffer()
		packer.start_file(file)
		packer.write_file(data)
		packer.close_file()
	packer.close()
	reader.close()
	return target


## A text field of a run summary, or "" when it is absent or null.
func _run_field(summary: Dictionary, key: String) -> String:
	var value: Variant = summary.get(key)
	return String(value) if value is String else ""

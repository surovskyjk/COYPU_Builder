extends GdUnitTestSuite
## The map and the live figures against the real backend in the real scene (T-328), on the Kralupy project with its run: the figures of the train are
## the backend's, a click on the map takes the view there and the cab along its track, N hides and shows the map, and what a frame costs.

const FIXTURE := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const MAIN := "res://scene/main.tscn"
const WAIT_S := 30.0
const GRAVITY := 9.80665
const BASE_MM := 1500.0
const FRAMES := 200
const FRAME_MS := 0.9

var _ready_s := IpcProcessSupervisor.startup_timeout_sec()
var _main: Node
var _window := Vector2i.ZERO


func before() -> void:
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, _ready_s)


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
	if _window != Vector2i.ZERO:
		get_window().size = _window
	Session._drop_project_caches()
	Backend.shutdown()


func _until(condition: Callable, timeout_s := WAIT_S) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		await get_tree().process_frame
	return bool(condition.call())


func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	_main = (load(MAIN) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	assert_bool(await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(FIXTURE))).is_true()
	assert_bool(await _until(func() -> bool: return _main.is_scene_ready(), _ready_s * 4.0)).is_true()
	assert_bool(await _until(func() -> bool: return _main.playback() != null and _main.playback().is_bound())).is_true()
	_main.playback().pause()
	_wiring().navigation().set_pin(NavigationCard.Pin.HERE)
	assert_bool(await _until(func() -> bool: return _wiring().card().is_open())).append_failure_message("the map did not come").is_true()
	return true


func _wiring() -> NavigationWiring:
	return _main.navigation()


func _figures() -> LiveFigures:
	return _wiring().navigation().figures


## At moments all along the run each figure is the table's at the train's station, and the cant deficiency that of its speed, its curve and its cant.
func test_the_trains_figures_are_the_backends() -> void:
	if not await _scene():
		return
	var playback: PlaybackController = _main.playback()
	var table: AlignmentTable = _main.drawn_table(playback.alignment_id())
	var curves := 0
	for step in 60:
		playback.seek(playback.duration() * step / 60.0)
		var figures := _figures().of_train(playback)
		var sample := table.sample(playback.lead_station())
		assert_float(figures.station_m).is_equal(playback.lead_station())
		assert_float(figures.cant_mm).is_equal(sample.cant_mm)
		assert_float(figures.height_m).is_equal(sample.elevation)
		assert_float(figures.gradient).is_equal(sample.gradient * playback.run_table().direction())
		if absf(sample.curvature) < 1e-4:
			continue
		curves += 1
		var balance := BASE_MM * figures.speed_ms * figures.speed_ms * absf(sample.curvature) / GRAVITY
		# The column is baked at the run's rows and read between them, so where the curve begins or the train brakes the two differ a little.
		assert_bool(is_finite(figures.deficiency_mm)).is_true()
		assert_float(figures.deficiency_mm).append_failure_message("at %s" % figures.station_m).is_equal_approx(balance - sample.cant_mm, 4.0)
	assert_int(curves).is_greater(5)


func _click(at: Vector2) -> void:
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = pressed
		event.position = at
		event.global_position = at
		get_viewport().push_input(event)


## Opens the small map as the keyboard does, by reaching it.
func _open_by_keys() -> void:
	_wiring().card()._clicked = false
	_wiring().card()._closed.grab_focus()
	assert_bool(await _until(func() -> bool: return _wiring().card().is_open())).append_failure_message("the small map did not open").is_true()


func test_a_click_on_the_map_takes_the_view_there() -> void:
	if not await _scene():
		return
	var cameras: CameraManager = _main.camera_manager()
	var playback: PlaybackController = _main.playback()
	var map := _wiring().card().map()
	playback.seek(playback.duration() * 0.5)
	cameras.set_mode(CameraManager.Mode.CAB)
	await get_tree().process_frame
	await get_tree().process_frame
	await _open_by_keys()  # in the cab of this window the card is small, so that the desk stays free
	map.set_width_m(3000.0)
	await get_tree().process_frame
	await get_tree().process_frame
	var table: AlignmentTable = _main.drawn_table(playback.alignment_id())
	var goal := playback.lead_station() + 600.0
	var on_line := table.position64_at(goal)
	_click(map.get_global_transform() * map.px_of(Vector2(on_line[0], on_line[2])))
	assert_float(playback.lead_station()).is_equal_approx(goal, 30.0)
	assert_int(cameras.mode()).is_equal(CameraManager.Mode.CAB)
	cameras.set_mode(CameraManager.Mode.FRONT)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_wiring().navigation().place().rides).is_true()
	goal = playback.lead_station() + 600.0
	on_line = table.position64_at(goal)
	_click(map.get_global_transform() * map.px_of(Vector2(on_line[0], on_line[2])))
	assert_float(playback.lead_station()).is_equal_approx(goal, 30.0)
	assert_int(cameras.mode()).is_equal(CameraManager.Mode.FRONT)
	await get_tree().process_frame
	await get_tree().process_frame
	var beside := map.plan_of(map.size * Vector2(0.15, 0.55))
	assert_float(_wiring().navigation().model.nearest(beside.x, beside.y)["distance"]).is_greater(150.0)
	_click(map.get_global_transform() * map.px_of(beside))
	assert_int(cameras.mode()).is_equal(CameraManager.Mode.ORBIT)
	assert_bool(await _until(func() -> bool:
		var focus := cameras.focus_point64()
		return Vector2(focus[0], focus[2]).distance_to(beside) < 1.0)).is_true()
	assert_bool(_figures().compute(_wiring().navigation().place()).of_train).is_false()


func test_n_hides_and_shows_the_map() -> void:
	if not await _scene():
		return
	var shell: UiShell = _main.shell()
	shell.focus_regions().focus(UiShell.REGION_VIEW)
	for open: bool in [false, true]:
		var key := InputEventKey.new()
		key.keycode = KEY_N
		key.pressed = true
		get_viewport().push_input(key)
		await get_tree().process_frame
		assert_bool(_wiring().card().is_open()).is_equal(open)


## While the train runs in the cab, the map and the figures take little of a frame on the main thread.
func test_what_a_frame_of_the_map_costs() -> void:
	if not await _scene():
		return
	_main.camera_manager().set_mode(CameraManager.Mode.CAB)
	var playback: PlaybackController = _main.playback()
	var card := _wiring().card()
	await get_tree().process_frame
	await get_tree().process_frame
	await _open_by_keys()
	var samples: Array[float] = []
	for index in FRAMES:
		playback.seek(playback.duration() * 0.4 + index / 60.0)
		var started := Time.get_ticks_usec()
		_figures()._made = -LiveFigures.REFRESH_MS
		_wiring()._process(1.0 / 60.0)  # the room over the desk
		card._process(1.0 / 60.0)
		samples.append((Time.get_ticks_usec() - started) / 1000.0)
		await get_tree().process_frame
	TimingBudget.assert_within_budget(self, samples, FRAME_MS, "the map and the figures of a frame")


## The file of the line has no cant, and its run was made with the one designed for its tier. Until the speeds are computed the deficiency is said
## to be without cant; the compute brings the designed one to the run that is bound.
func test_a_compute_gives_the_line_without_cant_its_designed_cant() -> void:
	if not await _scene():
		return
	var playback: PlaybackController = _main.playback()
	assert_str(playback.run_table().cant_source()).is_equal(RunTable.WITHOUT_CANT)
	assert_bool(_figures().of_train(playback).without_cant).is_true()
	var reply := await Backend.request("kinematics.compute", {"alignment_id": playback.alignment_id(), "job_id": Session.new_job_id()})
	assert_str(reply.type).append_failure_message(str(reply.error)).is_equal("res")
	assert_bool(await Session.fetch_runs()).is_true()
	assert_bool(await _until(func() -> bool: return not _figures().of_train(playback).without_cant)).is_true()
	var most := 0.0
	var designed := 0.0
	for step in 200:
		playback.seek(playback.duration() * step / 200.0)
		var figures := _figures().of_train(playback)
		assert_str(figures.cant_tier).is_equal("I150")
		most = maxf(most, figures.deficiency_mm)
		designed = maxf(designed, figures.cant_mm)
	assert_float(designed).is_greater(50.0)
	assert_float(most).is_between(20.0, 155.0)

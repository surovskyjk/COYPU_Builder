extends GdUnitTestSuite
## The tour of VR, live (T-325, acceptance 1): the chapters on the track, on the ride and at the rails, taken from start to end by the
## scripted hands of a [TourUser] on the Kralupy fixture, right-handed and left-handed: its line, its track's own meshes under the ray, its
## run and stops, flat synthetic ground beside the track or the made-up ground of the tour, and `Origin.auto_shift` on. Then the model of that line on the table.

const Chapter := XrTourChapters.Chapter
const Step := XrTourChapters.Step
const _Main := preload("res://scene/main.gd")
const _COYPU := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _READY_TIMEOUT_SEC := 60.0
const _SETTINGS := "user://vr_tour_live_settings.cfg"
const _GROUND_BELOW_M := 0.8
const _TILE_EDGE_M := 256.0
## Where the user is when the tour begins, and where the train is.
const _FROM_M := 6000.0
const _TRAIN_S := 900.0

var _world: Node3D
var _viewport: SubViewport
var _mock: MockXRInterface
var _table: AlignmentTable
var _corridor: TrackCorridor
var _trainset: TrainsetNode
var _playback: PlaybackController
var _collision: XrPointingCollision
var _session: XrSession
var _settings: UserSettings
var _user: TourUser
var _tiles: Array = []
var _made_up := false  # the project has no ground, and the tour lays its own (T-326)


func before() -> void:
	Backend.start()
	if not await LiveMarkup.wait_ready(_READY_TIMEOUT_SEC):
		return
	Origin.shift_to(0.0, 0.0, 0.0)
	await Backend.request("project.new", {})
	if not await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_COYPU)):
		return
	var alignment_id: String = Session.alignments()[0]["alignment_id"]
	_table = await Session.fetch_alignment_table(alignment_id)
	var info := await Backend.request("project.get", {})
	var base: Dictionary = info.result.get("base_point", {}) if info.result.get("base_point") != null else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	get_tree().root.add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_corridor = TrackCorridor.new()
	_world.add_child(_corridor)
	await _corridor.build(alignment_id, _table)
	var made: Dictionary = Session.runs()[0]
	var run := await Session.fetch_run_table(String(made["run_id"]))
	_trainset = TrainsetNode.build(await Session.fetch_trainset(String(made["trainset_id"])) as Dictionary)
	_world.add_child(_trainset)
	_playback = PlaybackController.new()
	get_tree().root.add_child(_playback)
	_playback.bind(_table, run, _trainset, TimelineState.new())


func after() -> void:
	Origin.auto_shift = false
	if _playback != null and is_instance_valid(_playback):
		_playback.unbind()
	for node: Node in [_viewport, _playback]:
		if node != null and is_instance_valid(node):
			node.free()
	Origin.bind_world(null)
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()
	Session._drop_project_caches()
	Backend.shutdown()


func before_test() -> void:
	if _playback == null:
		return
	_mock = MockXRInterface.register(true)
	var cameras := CameraManager.new()
	_world.add_child(cameras)
	_settings = UserSettings.new(_SETTINGS)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(cameras, _viewport, _world, _settings)
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	_session.welcome_on_enter = false
	_collision = XrPointingCollision.new()
	get_tree().root.add_child(_collision)
	_collision.set_terrain_source(func() -> Array: return _tiles)
	_collision.add_source("corridor", _track_meshes)
	_collision.set_viewpoint_source(_session.rig().head_render)
	_session.rig().set_collision(_collision)
	_session.rig().tour().setup(null, Callable(), Callable(), func(id: String, station_m: float) -> Dictionary:
		return _Main.xr_tour_rails_in(_corridor, id, station_m))
	_session.rig().set_places(func() -> Array[Dictionary]:
		return XrPlaces.gather("line", _table.station_start(), _table.station_end(), _playback.run_table().stops(), [], []))
	_playback.seek(_TRAIN_S)
	_user = TourUser.new(_session.rig(), _mock, get_tree())
	_user.after_frame = func() -> void: _collision.step(_session.rig().head_render())
	Origin.auto_shift = true


func after_test() -> void:
	Origin.auto_shift = false
	if FileAccess.file_exists(_SETTINGS):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_SETTINGS))
	for node: Node in [_session, _collision]:
		if node != null and is_instance_valid(node):
			node.free()
	for tile: Node in _tiles:
		tile.free()
	_tiles.clear()
	MockXRInterface.unregister()


func _enter(left_handed: bool, made_up := false) -> bool:
	if _playback == null:
		fail("the scene was not loaded")
		return false
	_settings.set_xr_flag(&"left_handed", left_handed)
	_session.bind_subject(_trainset, _playback, _table)
	_user.rest()
	_user.look(0.0, 0.0)
	assert_bool(_session.enter()).is_true()
	_session.rig().set_process(false)
	_made_up = made_up
	_collision.set_level_ground(_session.pointing().level_ground() if made_up else null)
	for station: float in [_FROM_M, _FROM_M + 200.0, _playback.lead_station(), _playback.lead_station() + 200.0]:
		_lay_ground(station)
	_session.rig().station_jump(_FROM_M)
	_user.frames(2)
	return true


func _tour() -> XrTour:
	return _session.rig().tour()


## Lets the pointing collision take up the meshes round the user.
func _settle() -> void:
	for turn in 40:
		_user.frames(3)
		await get_tree().process_frame


func _at(step: Step) -> bool:
	assert_str(Step.keys()[_tour().step()]).is_equal(Step.keys()[step])
	_user.rest()
	_user.frames(40)
	assert_str(Step.keys()[_tour().step()]).override_failure_message("%s ended without its deed" % Step.keys()[step]).is_equal(Step.keys()[step])
	return _tour().step() == step


func _done(step: Step) -> void:
	_user.frames(1)
	assert_str(_tour().card().ui().text()).override_failure_message("%s is not done: %s" % [Step.keys()[step],
			_tour().card().ui().note_text()]).is_equal("Well done.")
	_user.go_on()


## The user is `below` the track beside it, on the ground.
func _stands_on_the_ground(station: float) -> void:
	assert_float(_session.rig().anchor()[1]).is_equal_approx(_table.position64_at(station)[1] - (XrLevelGround.BESIDE_BELOW_M if _made_up else _GROUND_BELOW_M), 0.05)


func test_the_first_three_chapters(left: bool, made_up: bool, test_parameters := [[false, false], [true, false], [false, true]]) -> void:
	if not _enter(left, made_up):
		return
	var rig := _session.rig()
	_tour().start(rig, Chapter.TRACK)
	await _settle()
	_stands_on_the_ground(_FROM_M)
	_at(Step.LOOK)
	_user.look_at(_user.tracking_of(_tour().world_marks().marks()[0]["at"]))
	_user.frames(ceili(XrTourSteps.GAZE_S / TourUser.DT) + 1)
	_done(Step.LOOK)
	_user.look(0.0, 0.0)
	if not _at(Step.JUMPS):
		return
	var from := rig.head_position64()
	for index in 4:
		var ring: PackedFloat64Array = _tour().world_marks().marks()[index]["at"]
		assert_float(ring[1]).is_equal_approx(rig.anchor()[1], 0.2)
		assert_float(_user.jump_to(ring)).is_less(0.6)
		if index < 3:
			await _settle()
	assert_float(Origin.length64(Origin.diff64(rig.head_position64(), from))).is_between(18.0, 22.0)
	_done(Step.JUMPS)
	_at(Step.TURN)
	_user.stick(Vector2(-1.0, 0.0))
	_done(Step.TURN)
	_at(Step.RECENTRE)
	_user.hold(_user.holding(), &"by_button", 1.0)
	_done(Step.RECENTRE)
	assert_bool(_tour().is_chapter_done()).is_true()

	assert_bool(await _user.press_action(&"next")).is_true()
	assert_int(_tour().chapter()).is_equal(Chapter.RIDE)
	_user.frames(5)
	_at(Step.ENTER)
	assert_bool(await _user.follow_hint("Cab")).is_true()
	_done(Step.ENTER)
	_at(Step.START)
	_user.hold(_user.pointing(), &"ax_button")
	assert_bool(_playback.is_playing()).is_true()
	_done(Step.START)
	_at(Step.STOP)
	_user.go_on()
	_user.hold(_user.pointing(), &"ax_button")
	assert_bool(_playback.is_playing()).is_false()
	_done(Step.STOP)
	_at(Step.NEXT_STOP)
	var next := _tour().steps()._next_stop()
	assert_str(_tour().card().ui().text()).contains(String(next["name"]))
	assert_bool(await _user.follow_hint(rig.panel().ui().place_button(float(next["station_m"])))).is_true()
	assert_float(_playback.lead_station()).is_equal_approx(float(next["station_m"]), 1.0)
	_lay_ground(_playback.lead_station())
	_done(Step.NEXT_STOP)
	_at(Step.GET_OUT)
	assert_bool(await _user.follow_hint("Walk")).is_true()
	_done(Step.GET_OUT)
	assert_bool(_tour().is_chapter_done()).is_true()
	_stands_on_the_ground(_playback.lead_station())

	assert_bool(await _user.press_action(&"next")).is_true()
	assert_int(_tour().chapter()).is_equal(Chapter.MEASURE)
	await _settle()
	_at(Step.TAKE_MEASURE)
	assert_bool(await _user.follow_hint("Measure")).is_true()
	_done(Step.TAKE_MEASURE)
	_at(Step.RAILS)
	_user.close_panel()
	var rails := _tour().world_marks().marks()
	assert_int(rails.size()).is_equal(2)
	for rail in rails:
		_user.aim_at(_user.tracking_of(rail["at"]))
		_user.frames(1)
		assert_str(String(rig.pointer().hit().get("entity_id", ""))).override_failure_message("the ray met no track").is_equal(
				_table.alignment_id())
		_user.pull()
		_user.rest()
		_user.frames(20 if rail == rails[0] else 1)
	_done(Step.RAILS)
	_at(Step.CLEAR)
	var measured := float(rig.measure().result()["distance"])
	print("T-325 live: %s-handed, the rails measured %.3f m apart; the card says: %s" % ["left" if left else "right", measured,
			_tour().card().ui().text()])
	assert_float(measured).is_equal_approx(1.507, 0.08)
	assert_bool(await _user.follow_hint("Clear")).is_true()
	assert_bool(await _user.press_action(&"read")).is_true()
	_done(Step.CLEAR)
	assert_bool(_tour().is_chapter_done()).is_true()


func test_the_model_of_the_line() -> void:
	if not _enter(false):
		return
	var rig := _session.rig()
	_tour().start(rig, Chapter.MODEL)
	_user.frames(5)
	_at(Step.TABLE)
	assert_bool(await _user.follow_hint("Table")).is_true()
	_done(Step.TABLE)
	_at(Step.MOVE)
	_user.close_panel()
	_drag(false)
	_done(Step.MOVE)
	_at(Step.SCALE)
	_drag(true)
	_done(Step.SCALE)
	_at(Step.WALK_THERE)
	var place := rig.table_mode().focus()
	assert_bool(await _user.follow_hint("Walk")).is_true()
	_done(Step.WALK_THERE)
	assert_float(absf(rig.head_position64()[0] - place[0]) + absf(rig.head_position64()[2] - place[2])).is_less(0.05)
	assert_bool(_tour().is_chapter_done()).is_true()


## Blocker of 2026-12-26: the headset's shading rates were taken once, by the first entry, and every later one drew black. Entered, left by
## the user and entered again, ended by the runtime and gone on with, and with other samples and another scale while in VR: they are taken
## in every frame.
func test_every_entry_draws_with_the_headsets_shading() -> void:
	var sun := DirectionalLight3D.new()
	var env := WorldEnvironment.new()
	env.environment = Environment.new()
	_viewport.add_child(sun)
	_viewport.add_child(env)
	var follow := func() -> void: ViewLook.apply(Session.view().look(), env, sun, _viewport)
	Session.view().changed.connect(follow)
	for entry in 3:
		if not _enter(false):
			break
		assert_int(_viewport.vrs_mode).is_equal(Viewport.VRS_XR)
		assert_int(_viewport.vrs_update_mode).override_failure_message("entry %d" % (entry + 1)).is_equal(Viewport.VRS_UPDATE_ALWAYS)
		_viewport.msaa_3d = Viewport.MSAA_4X
		_viewport.scaling_3d_scale = 0.8
		assert_int(_viewport.vrs_update_mode).is_equal(Viewport.VRS_UPDATE_ALWAYS)
		_session._leave(entry == 1)
		assert_int(_viewport.vrs_mode).is_equal(Viewport.VRS_DISABLED)
	Session.view().changed.disconnect(follow)
	ViewLook.apply(ViewState.ENGINEERING, env, sun, _viewport)
	sun.free()
	env.free()


## Both hands before the user: one holds and pulls, or both hold and come apart.
func _drag(both: bool) -> void:
	for side in XrInput.SIDES:
		_mock.set_button(side, &"grip_click", both or side == _user.holding())
	for step in 12:
		for side in XrInput.SIDES:
			var apart := 0.3 + (0.01 * step if both else 0.0)
			var pose := Transform3D(Basis(), Vector3(-apart if side == XrInput.LEFT else apart, 1.0, -0.3 - (0.0 if both else 0.005 * step)))
			_mock.set_hand(side, pose, pose)
		_user.frames(1)
	for side in XrInput.SIDES:
		_mock.set_button(side, &"grip_click", false)


func _lay_ground(station: float) -> void:
	if _made_up:
		return
	var at := _table.position64_at(station)
	var half := _TILE_EDGE_M * 0.5
	var heights := PackedFloat32Array()
	heights.resize(HeightfieldMesh.SAMPLES)
	heights.fill(0.0)
	var tile := TerrainTile.new()
	_world.add_child(tile)
	tile.setup(Vector3i(_tiles.size(), 0, 0), PackedFloat64Array([at[0] - half, at[1] - _GROUND_BELOW_M, at[2] + half]), _TILE_EDGE_M, 1,
			heights)
	_tiles.append(tile)


func _track_meshes() -> Array:
	var out: Array = []
	for i in _corridor.chunk_count():
		out.append({"node": _corridor.wrapper_at(i), "entity_id": _corridor.alignment_id()})
	return out

extends GdUnitTestSuite
## The tour of VR (T-325, acceptance 1), through [MockXRInterface]: every chapter from its first step to its last by scripted hands, right
## and left, near the base point and far from it, each step done only by the user's own deed; what a project does not allow is left out with
## its sentence; the headset off and on in the middle of a step; and the ways out, back and past.

const Chapter := XrTourChapters.Chapter
const Step := XrTourChapters.Step
const _Main := preload("res://scene/main.gd")
const _LENGTH := 4000.0
const _SETTINGS := "user://vr_tour_settings.cfg"
const _SPEC := {
	"name": "Car", "length_m": 20.0, "width_m": 2.9, "height_m": 4.0, "floor_height_m": 1.1, "bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5, "wheel_diameter_m": 0.9, "mesh": null, "color": "#a0a0a0",
}
const _MAST := "11111111-2222-4333-8444-555555555555"
const _TOPIC := "99999999-2222-4333-8444-555555555555"
## What a backend says of a file held elsewhere: far too much for a card.
const _HELD := "The project file is held by the process 4711 of nobody on the computer PC-1 since 08:15, so it cannot be written; close it there, or remove the lock file beside it."


## Flat ground at the height `y` above the base point, wherever the render origin is.
class Ground extends XrPointingCollision:
	var y := 0.0

	func cast(from: Vector3, to: Vector3) -> Dictionary:
		var level := Origin.local(0.0, y, 0.0).y
		if from.y < level or to.y > level or from.y == to.y:
			return {}
		var at := from.lerp(to, (from.y - level) / (from.y - to.y))
		return {"position": at, "normal": Vector3.UP, "entity_id": "", "kind": "terrain", "distance": from.distance_to(at)}


class FakePlayback extends PlaybackController:
	var playing := false
	var bound := true
	var station := 1500.0
	var car: Car
	var run := RunTable.new()

	func is_bound() -> bool:
		return bound

	func toggle() -> void:
		playing = not playing

	func is_playing() -> bool:
		return playing

	func rate() -> float:
		return 1.0

	func run_table() -> RunTable:
		return run

	func lead_station() -> float:
		return station

	func seek_station(s: float) -> void:
		station = s
		pose()

	func pose() -> void:
		var anchor := Origin.local(0.0, 0.0, -station)
		var at := Transform3D(Basis(), anchor)
		car.apply_pose(at, at, at)


## Objects of three kinds, 2 km from the base point: masts, a tree, and a wire along the track.
class FakeObjects extends ObjectLayer:
	const AT := 2000.0
	var boxes := {
		"far mast": [40.0, Vector3(0.3, 8.0, 0.3)], "near mast": [10.0, Vector3(0.3, 8.0, 0.3)], "hidden sign": [2.0, Vector3(0.3, 3.0, 0.3)],
		"tree": [5.0, Vector3(6.0, 9.0, 6.0)], "wire": [1.0, Vector3(0.1, 0.1, 50.0)], "post": [60.0, Vector3(0.2, 1.4, 0.2)],
		"away": [900.0, Vector3(0.3, 8.0, 0.3)], "not fetched": [3.0, Vector3.ZERO],
	}

	func object_ids() -> Array:
		return boxes.keys()

	func kind_of(object_id: String) -> String:
		return "hidden" if object_id.begins_with("hidden") else "shown"

	func shows(kind: String) -> bool:
		return kind == "shown"

	func anchor_of(object_id: String) -> PackedFloat64Array:
		return PackedFloat64Array([AT + float(boxes[object_id][0]), 1.0, 0.0])

	func box_of(object_id: String) -> Dictionary:
		var size: Vector3 = boxes[object_id][1]
		if size == Vector3.ZERO:
			return {}
		# As the backend's meshes are: their own z axis is up.
		return {"at": Origin.offset64(anchor_of(object_id), Vector3.UP, size.y * 0.5), "size": Vector3(size.x, size.z, size.y),
				"basis": Basis(Vector3.RIGHT, -PI * 0.5), "height": size.y}


class FakeReview extends ReviewSession:
	var there := {}
	var refuse := false
	var unread := false  # the list cannot be read, and is empty since the project was opened
	var deletions := 0

	func author() -> String:
		return "Reviewer"

	func summary(topic_id: String) -> Dictionary:
		return there.get(topic_id, {}) if not unread else {}

	func is_list_read() -> bool:
		return not unread

	func refresh() -> bool:
		for frame in 4:
			await get_tree().process_frame
		return not unread

	func delete_topics(ids: PackedStringArray) -> IpcEnvelope:
		var envelope := IpcEnvelope.new()
		deletions += 1
		await get_tree().process_frame
		if refuse:
			envelope.type = "err"
			envelope.error = {"key": "project.locked", "message": "held by process 4711 on PC-1 for nobody"}
			return envelope
		for id in ids:
			there.erase(id)
		envelope.type = "res"
		return envelope


var _viewport: SubViewport
var _world: Node3D
var _session: XrSession
var _settings: UserSettings
var _mock: MockXRInterface
var _ground: Ground
var _playback: FakePlayback
var _trainset: TrainsetNode
var _markup: XrMarkupTool
var _review: FakeReview
var _user: TourUser
var _objects: Array = []
var _no_rails := false
var _made := 0
var _refuse_create := false
var _line: AlignmentTable = null
var _length := _LENGTH


func before_test() -> void:
	_objects = []
	_no_rails = false
	_made = 0
	_refuse_create = false
	_line = null
	_length = _LENGTH
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.view().set_look(ViewState.ENGINEERING)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	var cameras := CameraManager.new()
	_world.add_child(cameras)
	_settings = UserSettings.new(_SETTINGS)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(cameras, _viewport, _world, _settings)
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	_session.welcome_on_enter = false
	_mock = MockXRInterface.register(true)
	_ground = Ground.new()
	add_child(_ground)
	_rig().set_collision(_ground)
	_trainset = TrainsetNode.build({"trainset_id": "tour", "cars": [_SPEC.duplicate()]})
	_world.add_child(_trainset)
	_playback = FakePlayback.new()
	_playback.car = _trainset.car(0)
	_playback.run._stops = [{"name": "Dolní Lhota", "station_m": 1500.0}, {"name": "Horní Lhota", "station_m": 2600.0}] as Array[Dictionary]
	add_child(_playback)
	_review = FakeReview.new()
	add_child(_review)
	_markup = XrMarkupTool.new()
	_world.add_child(_markup)
	_markup.setup(_rig(), null, func() -> ReviewSession: return _review, func(_id: String) -> Dictionary: return {})
	_markup.set_process(false)
	_markup.set_request_override(_answer)
	_rig().tour().setup(_markup, func() -> ReviewSession: return _review, func(_at: PackedFloat64Array) -> Array: return _objects,
			func(_id: String, _s: float) -> Dictionary: return {} if _no_rails else {"inner": 1.435, "middle": 1.507})
	_rig().set_places(func() -> Array[Dictionary]: return XrPlaces.gather("line", 0.0, _length, _playback.run.stops(), [], []))
	_user = TourUser.new(_rig(), _mock, get_tree())
	_user.after_frame = _markup.update


func after_test() -> void:
	if FileAccess.file_exists(_SETTINGS):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_SETTINGS))
	for node: Node in [_session, _viewport, _playback, _ground, _review]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.bind_world(null)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.view().set_look(ViewState.ENGINEERING)
	TranslationServer.set_locale("en")


## `review.create`: the topic is there from now on, each with an id of its own.
func _answer(method: String, _params: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	if _refuse_create:
		envelope.type = "err"
		envelope.error = {"key": "project.locked", "message": _HELD}
		return envelope
	envelope.type = "res"
	var id := _TOPIC if _made == 0 else "%d%s" % [_made, _TOPIC.substr(1)]
	envelope.result = {"id": id}
	if method == "review.create":
		_made += 1
		_review.there[id] = {"id": id}
	return envelope


## 2 km to the north, then 2 km to the east.
func _bent() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	var rows := 401
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	for row in rows:
		var s := row * 10.0
		stations.append(s)
		positions.append(Vector3(0.0, 0.0, -s) if s <= 2000.0 else Vector3(s - 2000.0, 0.0, -2000.0))
		var turn := Quaternion() if s <= 2000.0 else Quaternion(Vector3.UP, -PI * 0.5)
		rotations.append_array(PackedFloat32Array([turn.x, turn.y, turn.z, turn.w]))
	envelope.result = {"alignment_id": "line", "row_count": rows, "station_start": 0.0, "station_end": 4000.0}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations}
	var zeros := PackedFloat32Array()
	zeros.resize(rows)
	for column: String in ["roll", "pitch", "cant_mm", "curvature", "gradient", "elevation"]:
		envelope.blobs[column] = zeros
	return AlignmentTable.from_envelope(envelope)


func _straight(length: float) -> AlignmentTable:
	if _line != null:
		return _line
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "line", "row_count": 3, "station_start": 0.0, "station_end": length}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, length * 0.5, length]),
		"position": PackedVector3Array([Vector3.ZERO, Vector3(0.0, 0.0, -length * 0.5), Vector3(0.0, 0.0, -length)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]),
	}
	for column: String in ["roll", "pitch", "cant_mm", "curvature", "gradient", "elevation"]:
		envelope.blobs[column] = PackedFloat32Array([0.0, 0.0, 0.0])
	return AlignmentTable.from_envelope(envelope)


func _rig() -> XrRig:
	return _session.rig()


func _tour() -> XrTour:
	return _rig().tour()


func _card() -> XrTourCardUi:
	return _tour().card().ui()


## In VR beside the line, with the run bound (or without one), the render origin `shifted` away from the base point.
func _enter(left_handed := false, shifted := false, with_run := true) -> void:
	_settings.set_xr_flag(&"left_handed", left_handed)
	_session.bind_subject(_trainset if with_run else null, _playback if with_run else null, _straight(_length))
	if shifted:
		Origin.shift_to(5200.0, 0.0, -3100.0)
	_playback.pose()
	_user.rest()
	_user.look(0.0, 0.0)
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)
	_user.frames(2)


func _start(chapter: Chapter) -> void:
	_tour().start(_rig(), chapter)
	_user.frames(2)


## The present step is `step`, its words are on the card, and nothing but time passing does not end it.
func _waits(step: Step) -> void:
	assert_bool(_tour().is_running() and not _tour().is_chapter_done()).override_failure_message("the chapter is over before %s"
			% Step.keys()[step]).is_true()
	assert_str(Step.keys()[_tour().step()]).is_equal(Step.keys()[step])
	_user.rest()
	_user.frames(30, 0.1)
	assert_str(Step.keys()[_tour().step()]).override_failure_message("%s ended without its deed" % Step.keys()[step]).is_equal(Step.keys()[step])
	assert_str(_card().title_text()).is_equal(XrTourChapters.step_title(step))
	assert_str(_card().text()).is_not_empty()


## How far `at` lies from straight ahead of the user, in degrees.
func _aside_deg(at: PackedFloat64Array) -> float:
	var head := _mock.head()
	var ahead := Basis(Vector3.UP, XrSession.yaw_of(head.basis)) * Vector3.FORWARD
	return rad_to_deg(ahead.angle_to(_user.tracking_of(at) - head.origin))


## The deed was seen: the card says so, both hands feel it, and the next step comes.
func _is_done(step: Step, said := "Well done.") -> void:
	_user.frames(1)
	assert_str(_card().text()).override_failure_message("%s is not done: %s" % [Step.keys()[step], _card().note_text()]).is_equal(said)
	_user.go_on()


func _shows(kind: StringName) -> Array[Dictionary]:
	var shown := _tour().world_marks().marks()
	assert_int(shown.size()).is_greater(0)
	assert_str(String(shown[0]["kind"])).is_equal(String(kind))
	return shown


# --- the chapters, start to end ---

const _USERS := [[false, false], [true, false], [false, true]]


func test_on_the_track(left: bool, shifted: bool, test_parameters := _USERS) -> void:
	_enter(left, shifted)
	_start(Chapter.TRACK)
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	assert_float(absf(_rig().head_position64()[0])).is_equal_approx(XrWalkMode.SIDE_M, 0.05)
	_waits(Step.LOOK)
	var spot := _shows(XrTourMarks.SPOT)[0]
	assert_float(_aside_deg(spot["at"])).is_between(XrTourSteps.SPOT_LEAST_DEG, 60.0)
	assert_float(_card().way().x).is_equal(-1.0)
	_user.look_at(_user.tracking_of(spot["at"]))
	_user.frames(ceili(XrTourSteps.GAZE_S / TourUser.DT) + 1)
	_is_done(Step.LOOK)
	_user.look(0.0, 0.0)
	_waits(Step.JUMPS)
	var from := _rig().head_position64()
	for index in 4:
		assert_int(_tour().step()).is_equal(Step.JUMPS)
		var ring: PackedFloat64Array = _shows(XrTourMarks.RING)[index]["at"]
		assert_float(ring[1]).is_equal_approx(0.0, 1e-3)
		assert_float(_user.jump_to(ring)).is_less(0.5)
		_user.frames(10 if index < 3 else 0)
		if index == 0:
			assert_str(_card().note_text()).is_equal("5 m of 20 m")
	assert_float(Origin.length64(Origin.diff64(_rig().head_position64(), from))).is_greater(XrTourSteps.JUMPS_M - XrTourSteps.RING_REACHED_M)
	_is_done(Step.JUMPS)
	_waits(Step.TURN)
	_user.stick(Vector2(1.0, 0.0))
	_is_done(Step.TURN)
	_waits(Step.RECENTRE)
	_user.hold(_user.holding(), &"by_button", 0.3)
	assert_int(_tour().step()).is_equal(Step.RECENTRE)
	_user.hold(_user.holding(), &"by_button", 1.0)
	_is_done(Step.RECENTRE)
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_bool(_tour().is_taken(Chapter.TRACK)).is_true()


func test_the_ride(left: bool, shifted: bool, test_parameters := _USERS) -> void:
	_enter(left, shifted)
	_playback.playing = true
	_start(Chapter.RIDE)
	assert_bool(_playback.playing).is_false()
	_waits(Step.ENTER)
	assert_bool(await _user.follow_hint("Cab")).is_true()
	_is_done(Step.ENTER)
	_waits(Step.START)
	_user.hold(_user.pointing(), &"ax_button")
	assert_bool(_playback.playing).is_true()
	_is_done(Step.START)
	_waits(Step.STOP)
	# The train stands by itself when the headset comes off: that is not the user's stop.
	_rig().pause_train()
	_user.frames(20)
	assert_int(_tour().step()).is_equal(Step.STOP)
	assert_str(_card().text()).contains("The train stands.")
	_user.hold(_user.pointing(), &"ax_button")
	_user.frames(20)
	assert_int(_tour().step()).is_equal(Step.STOP)
	_user.hold(_user.pointing(), &"ax_button")
	_is_done(Step.STOP)
	_waits(Step.NEXT_STOP)
	assert_str(_card().text()).contains("Horní Lhota")
	assert_bool(await _user.follow_hint("Place2")).is_true()
	assert_float(_playback.station).is_equal(2600.0)
	_is_done(Step.NEXT_STOP)
	_waits(Step.GET_OUT)
	assert_bool(await _user.follow_hint("Walk")).is_true()
	_is_done(Step.GET_OUT)
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_float(_rig().head_position64()[2]).is_equal_approx(-2600.0, 1.0)


func test_measuring(left: bool, shifted: bool, test_parameters := _USERS) -> void:
	_enter(left, shifted)
	_start(Chapter.MEASURE)
	# Clear of the train, which stands at 1500 m.
	assert_float(absf(-_rig().head_position64()[2] - 1500.0)).is_greater(40.0)
	_waits(Step.TAKE_MEASURE)
	assert_bool(await _user.follow_hint("Measure")).is_true()
	_is_done(Step.TAKE_MEASURE)
	_waits(Step.RAILS)
	var rails := _shows(XrTourMarks.STRETCH)
	assert_int(rails.size()).is_equal(2)
	# Two points on one rail, then along the track, are a measurement but not this one.
	for off: Array in [[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, 1.507, 1.0]]:
		_point(rails[0]["at"], Vector3(off[0], 0.0, off[1]))
		_point(rails[0]["at"], Vector3(off[2], 0.0, off[3]))
		_user.frames(20)
		assert_int(_tour().step()).is_equal(Step.RAILS)
		assert_str(_card().note_text()).starts_with("That was")
	_point(rails[0]["at"], Vector3.ZERO)
	_user.frames(20)
	assert_str(_card().note_text()).is_equal("The first point is set. Now the other rail.")
	_point(rails[1]["at"], Vector3(0.02, 0.0, 0.03))
	_user.frames(1)
	assert_str(_card().text()).is_equal("Well done.")
	# A pull too many, while the card still praises: no new measurement in the place of this one.
	var measured := _rig().measure().point_b()
	_user.aim_at(_user.tracking_of(rails[0]["at"]))
	_user.frames(1)
	_user.pull()
	_user.rest()
	assert_array(Array(_rig().measure().point_b())).is_equal(Array(measured)).is_not_empty()
	_user.go_on()
	_waits(Step.CLEAR)
	assert_str(_card().text()).contains("1.435 m").contains("1.507 m").contains(
			Fmt.length_m(float(_rig().measure().result()["distance"]), 3))
	assert_bool(await _user.follow_hint("Clear")).is_true()
	# The comparison is what the chapter is for: it stays until the user has read it.
	assert_bool(_rig().measure().has_measurement()).is_false()
	_waits(Step.CLEAR)
	assert_str(_card().text()).contains("1.435 m").contains("1.507 m")
	assert_str(_card().note_text()).contains("Next")
	assert_bool(await _user.press_action(&"read")).is_true()
	_is_done(Step.CLEAR)
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_bool(_rig().is_measuring()).is_false()


## The ray to `at` moved by `off`, and the trigger.
func _point(at: PackedFloat64Array, off: Vector3) -> void:
	_user.close_panel()
	_user.aim_at(_user.tracking_of(Origin.offset64(at, off)))
	_user.frames(1)
	_user.pull()
	_user.rest()
	_user.frames(1)


func test_a_markup(left: bool, shifted: bool, test_parameters := _USERS) -> void:
	var mast := {"id": _MAST, "at": PackedFloat64Array([-3.0, 3.5, -1200.0]), "size": Vector3(0.4, 7.0, 0.4), "basis": Basis()}
	_objects = [mast]
	_enter(left, shifted)
	_rig().set_pick_ray(_pick_mast)
	_start(Chapter.REMARK)
	assert_float(_rig().head_position64()[2]).is_equal_approx(-1200.0 + XrTourSteps.OBJECT_ALONG_M, 0.1)
	_waits(Step.TAKE_MARKUP)
	assert_bool(await _user.follow_hint("Markup")).is_true()
	_is_done(Step.TAKE_MARKUP)
	_waits(Step.MARK)
	_shows(XrTourMarks.FRAME)
	# The ground beside it is a markup too, but not the one: the card says so, and Cancel takes it back.
	_point(mast["at"], Vector3(-4.0, -3.5, 0.0))
	_user.frames(20)
	assert_int(_tour().step()).is_equal(Step.MARK)
	assert_str(_card().note_text()).contains("Cancel")
	_rig().panel().ui().markup_page().button("Cancel").pressed.emit()
	_point(mast["at"], Vector3(0.0, -2.0, 0.0))
	_is_done(Step.MARK)
	_waits(Step.FILL)
	var page := _rig().panel().ui().markup_page()
	if not _rig().panel().visible:
		_user.hold(_user.holding(), &"by_button")
	assert_bool(await _user.press_on(_rig().panel(), page.button_of(XrMarkupTool.QUESTION))).is_true()
	assert_int(_tour().step()).is_equal(Step.FILL)
	assert_bool(await _user.press_on(_rig().panel(), page.button_of("markup.check_position"))).is_true()
	_is_done(Step.FILL)
	_waits(Step.SAVE)
	assert_bool(await _user.press_on(_rig().panel(), page.button("Save"))).is_true()
	# The markup is made, and the list of the topics is still being read: the step waits for it, and does not start over.
	_user.frames(20)
	assert_int(_tour().step()).is_equal(Step.SAVE)
	for frame in 6:
		await get_tree().process_frame
	_is_done(Step.SAVE)
	assert_bool(_review.there.has(_TOPIC)).is_true()
	_waits(Step.SEE)
	assert_str(_card().text()).contains("Review tab")
	assert_array(_tour().steps().remarks()).contains_exactly([_TOPIC])
	assert_bool(await _user.press_action(&"delete")).is_true()
	await _backend_answers()
	_is_done(Step.SEE, "The markup is deleted.")
	assert_bool(_review.there.is_empty()).is_true()
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_bool(_markup.is_on()).is_false()


func _backend_answers() -> void:
	for frame in 6:
		await get_tree().process_frame


## A markup on the ring, moved by `off`, with a text, saved, from the step that asks for it to the one after.
func _make_markup(off := Vector3.ZERO) -> void:
	_markup.set_on(true)
	_user.frames(2)
	if _tour().step() == Step.TAKE_MARKUP:
		_user.go_on()
	assert_int(_tour().step()).is_equal(Step.MARK)
	_point(_shows(XrTourMarks.RING)[0]["at"], off)
	_user.go_on()
	_rig().panel().ui().markup_page().choose_text("markup.note_for_later")
	_user.frames(3)
	await _markup.save()
	await _backend_answers()
	_user.frames(1)
	_user.go_on()
	_user.go_on()
	assert_int(_tour().step()).is_equal(Step.SEE)


## The backend does not delete it: the card says so, never that it is done, and goes on offering it.
func test_a_refused_deletion_is_said_and_offered_again() -> void:
	_enter()
	_start(Chapter.REMARK)
	await _make_markup()
	_review.refuse = true
	assert_bool(await _user.press_action(&"delete")).is_true()
	await _backend_answers()
	_user.frames(200)
	assert_int(_tour().step()).is_equal(Step.SEE)
	assert_bool(_tour().is_chapter_done()).is_false()
	assert_str(_card().note_text()).contains("was not deleted").not_contains("4711").not_contains("PC-1")
	assert_object(_card().action_button(&"delete")).is_not_null()
	# The list of the chapters says it as well.
	_tour().end(_rig())
	var ui := _rig().panel().ui()
	assert_bool(await _user.press_panel("TakeTour")).is_true()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("ChaptersForget"))).is_true()
	await _backend_answers()
	assert_bool(ui.button("ChaptersForget").visible).is_true()
	assert_str((ui.guide_pages()._chapters_note as Label).text).contains("was not deleted")
	_review.refuse = false
	assert_bool(await _user.press_on(_rig().panel(), ui.button("ChaptersForget"))).is_true()
	await _backend_answers()
	assert_bool(_review.there.is_empty()).is_true()
	assert_bool(ui.button("ChaptersForget").visible).is_false()
	assert_str((ui.guide_pages()._chapters_note as Label).text).is_empty()


## The list was not read, so nobody knows whether the topic is there: that is no deletion, and the offer stays.
func test_an_unread_list_is_not_a_deletion() -> void:
	_enter()
	_start(Chapter.REMARK)
	await _make_markup()
	_review.unread = true
	assert_bool(await _user.press_action(&"delete")).is_true()
	assert_str(_card().text()).is_equal("Deleting…")
	await _backend_answers()
	_user.frames(200)
	assert_int(_tour().step()).is_equal(Step.SEE)
	assert_str(_card().note_text()).contains("was not deleted")
	assert_object(_card().action_button(&"delete")).is_not_null()
	assert_int(_review.deletions).is_equal(0)
	_review.unread = false
	assert_int(_tour().steps().remarks().size()).is_equal(1)
	assert_bool(await _user.press_action(&"delete")).is_true()
	await _backend_answers()
	_is_done(Step.SEE, "The markup is deleted.")
	assert_bool(_review.there.is_empty()).is_true()


## Deleted on the desktop while the card tells of its marker: the card does not go on telling of it, nor does Back.
func test_a_markup_deleted_on_the_desktop_is_told_of_no_more() -> void:
	_enter()
	_start(Chapter.REMARK)
	await _make_markup()
	_user.frames(20)
	_review.there.clear()
	_is_done(Step.SEE, "The markup is deleted.")
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_bool(await _user.press_card("TourBack")).is_true()
	_user.frames(5)
	assert_int(_tour().step()).is_not_equal(Step.SEE)


## Back, and another markup: the tour knows both, and Delete removes both. After that Back offers neither again.
func test_every_markup_the_tour_made_is_deleted() -> void:
	_enter()
	_start(Chapter.REMARK)
	await _make_markup()
	assert_bool(await _user.press_card("TourBack")).is_true()
	await _make_markup(Vector3(0.3, 0.0, 0.3))
	assert_int(_review.there.size()).is_equal(2)
	assert_int(_tour().steps().remarks().size()).is_equal(2)
	assert_str(_card().note_text()).contains("made by the tour: 2")
	assert_bool(await _user.press_action(&"delete")).is_true()
	await _backend_answers()
	_is_done(Step.SEE, "The markup is deleted.")
	assert_bool(_review.there.is_empty()).is_true()
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_bool(await _user.press_card("TourBack")).is_true()
	_user.frames(5)
	assert_int(_tour().step()).is_not_equal(Step.SEE)
	assert_object(_card().action_button(&"delete")).is_null()


func test_a_kept_markup_stays() -> void:
	_enter()
	_start(Chapter.REMARK)
	await _make_markup()
	assert_bool(await _user.press_action(&"keep")).is_true()
	_is_done(Step.SEE, "The markup stays in the project.")
	assert_int(_review.there.size()).is_equal(1)


## A markup still being saved when the user ends the tour is the tour's too; one made afterwards is not.
func test_a_markup_saved_after_the_end_is_the_tours_and_the_next_is_not() -> void:
	_enter()
	_start(Chapter.REMARK)
	_markup.set_on(true)
	_user.go_on()
	_point(_shows(XrTourMarks.RING)[0]["at"], Vector3.ZERO)
	_user.go_on()
	_rig().panel().ui().markup_page().choose_text("markup.note_for_later")
	_markup.save()
	_tour().end(_rig())
	await _backend_answers()
	assert_int(_tour().steps().remarks().size()).is_equal(1)
	_markup.set_on(true)
	_point(PackedFloat64Array([1.0, 0.0, -100.0]), Vector3.ZERO)
	_markup.press({"position": PackedFloat64Array([1.0, 0.0, -100.0]), "entity_id": "", "kind": "terrain"})
	_rig().panel().ui().markup_page().choose_text("markup.note_for_later")
	await _markup.save()
	assert_int(_review.there.size()).is_equal(2)
	assert_int(_tour().steps().remarks().size()).is_equal(1)


## What the backend says of a refused save is for the log: the card keeps to a sentence.
func test_a_refused_save_is_said_in_a_short_sentence() -> void:
	_enter()
	_start(Chapter.REMARK)
	_markup.set_on(true)
	_user.go_on()
	_point(_shows(XrTourMarks.RING)[0]["at"], Vector3.ZERO)
	_user.go_on()
	_refuse_create = true
	_rig().panel().ui().markup_page().choose_text("markup.note_for_later")
	await _markup.save()
	_user.frames(200)
	assert_int(_tour().step()).is_equal(Step.MARK)
	assert_str(_card().note_text()).is_equal("The topic could not be made.")
	assert_str(_rig().panel().ui().markup_page().status_text()).is_equal("The topic could not be made.")


## The app offers what is upright, slim, drawn and near, the nearest first, and the frame goes round its foot.
func test_the_app_offers_masts_and_signs_to_mark() -> void:
	var layer: FakeObjects = auto_free(FakeObjects.new())
	var offered := _Main.xr_tour_objects_in(layer, PackedFloat64Array([FakeObjects.AT, 0.0, 0.0]))
	assert_array(offered.map(func(box: Dictionary) -> String: return box["id"])).contains_exactly(["near mast", "far mast", "post"])
	assert_vector(offered[0]["size"]).is_equal(Vector3(0.3, 0.3, 2.6))
	assert_float((offered[0]["at"] as PackedFloat64Array)[1]).is_equal_approx(1.0 + 1.3, 1e-5)
	assert_vector(offered[2]["size"]).is_equal_approx(Vector3(0.2, 0.2, 1.4), Vector3.ONE * 1e-6)


## An object whose own z axis is up is framed upright, with the arrow above it.
func test_the_frame_stands_as_its_object_does() -> void:
	var marks: XrTourMarks = auto_free(XrTourMarks.new())
	add_child(marks)
	var frame := {"kind": XrTourMarks.FRAME, "at": PackedFloat64Array([5000.0, 2.0, 0.0]), "size": Vector3(0.3, 0.4, 2.6),
			"basis": Basis(Vector3.RIGHT, -PI * 0.5)}
	marks.show_marks([frame] as Array[Dictionary])
	var node := marks.get_child(0) as MeshInstance3D
	var bounds := node.mesh.get_aabb()
	assert_float(bounds.position.y).is_equal_approx(-1.4, 0.03)
	assert_float(bounds.end.y).is_between(2.0, 2.1)
	assert_float(bounds.size.x).is_less(0.7)
	assert_float(node.position.x).is_equal_approx(5000.0, 0.01)


## An object far from the line, or beside the train, is passed over for the next; without any, a ring on the ground is marked.
func test_an_object_away_from_the_line_or_behind_the_train_is_not_the_one() -> void:
	var good := {"id": _MAST, "at": PackedFloat64Array([-3.0, 1.3, -1200.0]), "size": Vector3(0.4, 2.6, 0.4), "basis": Basis()}
	var far := good.duplicate()
	far["at"] = PackedFloat64Array([-40.0, 1.3, -1480.0])
	var hidden := good.duplicate()
	hidden["at"] = PackedFloat64Array([-3.0, 1.3, -1500.0])
	_objects = [hidden, far, good]
	_enter()
	_start(Chapter.REMARK)
	assert_array(Array(_tour().steps()._object["at"])).is_equal(Array(good["at"]))
	_objects = [hidden, far]
	_start(Chapter.REMARK)
	assert_dict(_tour().steps()._object).is_empty()


## The scene's pick: the mast's box round its place, else the ground.
func _pick_mast(from: Vector3, direction: Vector3) -> Dictionary:
	var centre := Origin.local_of(PackedFloat64Array([-3.0, 3.5, -1200.0]))
	var met: Variant = AABB(centre - Vector3(0.2, 3.5, 0.2), Vector3(0.4, 7.0, 0.4)).intersects_ray(from, direction)
	if met != null:
		return {"position": Origin.render_to_base(met), "normal": -direction, "entity_id": _MAST, "kind": "object",
				"distance": from.distance_to(met)}
	var hit := _ground.cast(from, from + direction * 200.0)
	if not hit.is_empty():
		hit["position"] = Origin.render_to_base(hit["position"])
	return hit


func test_the_model(left: bool, shifted: bool, test_parameters := _USERS) -> void:
	_enter(left, shifted)
	_start(Chapter.MODEL)
	_waits(Step.TABLE)
	assert_bool(await _user.follow_hint("Table")).is_true()
	_is_done(Step.TABLE)
	_waits(Step.MOVE)
	var table := _rig().table_mode()
	_hands(0.3, 0.0)
	_mock.set_button(_user.holding(), &"grip_click", true)
	for step in 12:
		_hands(0.3, 0.005 * step)
		_user.frames(1)
	_mock.set_button(_user.holding(), &"grip_click", false)
	_is_done(Step.MOVE)
	_waits(Step.SCALE)
	for side in XrInput.SIDES:
		_mock.set_button(side, &"grip_click", true)
	for step in 12:
		_hands(0.3 + 0.01 * step, 0.0)
		_user.frames(1)
	for side in XrInput.SIDES:
		_mock.set_button(side, &"grip_click", false)
	_is_done(Step.SCALE)
	_waits(Step.WALK_THERE)
	var ring := _shows(XrTourMarks.RING)[0]
	assert_array(Array(ring["at"])).is_equal(Array(table.focus()))
	var place := table.focus()
	assert_bool(await _user.follow_hint("Walk")).is_true()
	_is_done(Step.WALK_THERE)
	assert_float(_rig().head_position64()[0]).is_equal_approx(place[0], 0.01)
	assert_float(_rig().head_position64()[2]).is_equal_approx(place[2], 0.01)
	assert_bool(_tour().is_chapter_done()).is_true()


## Both hands before the user, `apart` from the middle and moved forward by `ahead`.
func _hands(apart: float, ahead: float) -> void:
	for side in XrInput.SIDES:
		var pose := Transform3D(Basis(), Vector3(-apart if side == XrInput.LEFT else apart, 1.0, -0.3 - ahead))
		_mock.set_hand(side, pose, pose)


func test_comfort(left: bool, _shifted: bool, test_parameters := _USERS) -> void:
	_enter(left)
	_start(Chapter.COMFORT)
	var before := {"snap": _settings.xr_snap_deg(), "edges": _settings.xr_vignette(), "text": _settings.xr_text_scale()}
	for step: Step in [Step.TURNING, Step.EDGES, Step.SITTING, Step.TEXT]:
		_waits(step)
		var said := _card().action_button(&"change").text
		assert_bool(await _user.press_action(&"change")).is_true()
		_user.frames(20)
		assert_int(_tour().step()).is_equal(step)
		assert_str(_card().action_button(&"change").text).is_not_equal(said)
		assert_bool(await _user.press_action(&"keep")).is_true()
		_is_done(step)
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_int(_settings.xr_snap_deg()).is_not_equal(before["snap"])
	assert_bool(_settings.xr_vignette()).is_not_equal(before["edges"])
	assert_bool(_settings.xr_flag(&"seated")).is_true()
	assert_float(_settings.xr_text_scale()).is_greater(before["text"])
	assert_float(_tour().card().scale.x).is_equal_approx(_settings.xr_text_scale(), 1e-5)


# --- what the project does not allow ---

func test_a_chapter_without_what_it_needs_is_left_out_with_a_sentence() -> void:
	_enter(false, false, false)
	var steps := _tour()
	assert_str(steps.missing(_rig(), Chapter.RIDE)).is_equal(XrRig.reason_text(XrRig.CAB_NO_RUN))
	for chapter: Chapter in [Chapter.TRACK, Chapter.MEASURE, Chapter.REMARK, Chapter.MODEL, Chapter.COMFORT]:
		assert_str(steps.missing(_rig(), chapter)).is_empty()
	# The ride is passed over, and the next chapter's first card says why.
	_start(Chapter.RIDE)
	assert_int(_tour().chapter()).is_equal(Chapter.MEASURE)
	assert_str(_card().note_text()).is_equal("The ride: %s" % XrRig.reason_text(XrRig.CAB_NO_RUN))
	_no_rails = true
	assert_str(steps.missing(_rig(), Chapter.MEASURE)).contains("no rails")
	_user.frames(20)
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_str(_card().note_text()).contains("no rails")
	_session.bind_subject(null, null, null)
	for chapter: Chapter in [Chapter.TRACK, Chapter.MEASURE, Chapter.REMARK, Chapter.MODEL]:
		assert_str(steps.missing(_rig(), chapter)).contains("no line")
	_tour().setup(_markup, func() -> ReviewSession: return null, Callable(), Callable())
	_session.bind_subject(null, null, _straight(_length))
	assert_str(steps.missing(_rig(), Chapter.REMARK)).contains("open project")


## The card at a chapter's end names the next one that can be taken, and says of every one between why it cannot.
func test_the_end_of_a_chapter_names_one_that_can_be_taken() -> void:
	_enter(false, false, false)
	_no_rails = true
	_tour().setup(_markup, func() -> ReviewSession: return null, Callable(), func(_id: String, _s: float) -> Dictionary: return {})
	_start(Chapter.TRACK)
	while not _tour().is_chapter_done():
		assert_bool(await _user.press_card("TourSkip")).is_true()
	assert_str(_card().text()).contains("The model").not_contains("The ride")
	assert_str(_card().note_text()).is_equal("Not possible here: The ride (no run), Measuring (no rails), A markup (no open project).")
	assert_bool(await _user.press_action(&"next")).is_true()
	assert_int(_tour().chapter()).is_equal(Chapter.MODEL)
	assert_str(_card().note_text()).starts_with("Not possible here: The ride (no run)")
	# One reason for several is said once.
	_session.bind_subject(null, null, null)
	_start(Chapter.MEASURE)
	assert_int(_tour().chapter()).is_equal(Chapter.COMFORT)
	assert_str(_card().note_text()).starts_with("Measuring, A markup, The model: ")
	assert_str(_card().note_text()).ends_with("There is no line here. Load an alignment on the desktop first.")


func test_a_chapter_skipped_through_is_not_taken() -> void:
	_enter()
	_start(Chapter.TRACK)
	while not _tour().is_chapter_done():
		assert_bool(await _user.press_card("TourSkip")).is_true()
	assert_str(_card().title_text()).is_equal("You skipped this chapter")
	assert_bool(_tour().is_taken(Chapter.TRACK)).is_false()
	_start(Chapter.TRACK)
	for press in 2:
		assert_bool(await _user.press_card("TourSkip")).is_true()
	_user.stick(Vector2(1.0, 0.0))
	_is_done(Step.TURN)
	assert_bool(await _user.press_card("TourSkip")).is_true()
	assert_str(_card().title_text()).is_equal("This chapter is done")
	assert_bool(_tour().is_taken(Chapter.TRACK)).is_true()


## A project another program holds opens read-only: no markup can be saved in it until it is saved as another file.
func test_a_read_only_project_leaves_the_markup_out() -> void:
	_enter()
	var info := {"project_id": "p-1", "name": "Dolní Lhota", "path": "user://a.coypub", "dirty": false, "read_only": true, "alignments": []}
	Session.set_project_info(info)
	_session.bind_subject(_trainset, _playback, _straight(_length))
	assert_str(_tour().missing(_rig(), Chapter.REMARK)).contains("read-only")
	assert_str(_tour().missing(_rig(), Chapter.MEASURE)).is_empty()
	Session.set_project_state({"project_id": "p-1", "name": "Dolní Lhota", "path": "user://b.coypub", "dirty": false})
	assert_str(_tour().missing(_rig(), Chapter.REMARK)).is_empty()
	info["read_only"] = false
	Session.set_project_info(info)
	assert_str(_tour().missing(_rig(), Chapter.REMARK)).is_empty()
	Session.set_project_info({})


func test_a_step_the_line_or_the_run_has_no_place_for_is_left_out() -> void:
	_length = 15.0
	_enter(false, false, false)
	_start(Chapter.TRACK)
	assert_str(_card().note_text()).contains("too short")
	await _user.press_card("TourSkip")
	assert_int(_tour().step()).is_equal(Step.TURN)
	_tour().end(_rig())
	_length = _LENGTH
	_playback.run._stops = [{"name": "Dolní Lhota", "station_m": 1510.0}] as Array[Dictionary]
	_session.bind_subject(_trainset, _playback, _straight(_length))
	_start(Chapter.RIDE)
	assert_str(_card().note_text()).contains("no other stop")
	assert_bool(_tour()._list.has(Step.NEXT_STOP)).is_false()


## At the end of the line the user faces the other way along it, and the rings lie before them.
func test_the_rings_lie_before_the_user_at_the_end_of_the_line() -> void:
	_length = 100.0
	_playback.station = 0.0
	_enter()
	_rig().place_at(PackedFloat64Array([3.0, 0.0, -97.0]), 0.0)
	_start(Chapter.TRACK)
	_tour().skip(_rig())
	_user.frames(2)
	for ring in _shows(XrTourMarks.RING):
		assert_float(-(ring["at"] as PackedFloat64Array)[2]).is_between(0.0, 97.0)
		assert_float(_user.tracking_of(ring["at"]).z).is_less(0.0)


# --- only the step's own deed ends it ---

## The first marker is never behind the user, wherever they look and stand: on a chair that does not turn, the tour could not begin.
func test_the_first_marker_is_never_behind_the_user() -> void:
	_enter()
	_start(Chapter.TRACK)
	for x: float in [-3.5, 0.0, 3.5, 30.0]:
		for yaw in range(-180, 180, 30):
			_rig().place_at(PackedFloat64Array([x, 0.0, -1000.0]), deg_to_rad(yaw))
			_user.look(20.0, -30.0)
			_tour()._enter(_rig(), 0, 1)
			var aside := _aside_deg(_shows(XrTourMarks.SPOT)[0]["at"])
			assert_float(aside).override_failure_message("at %.1f m, turned %d°: %.0f° aside" % [x, yaw, aside]).is_between(
					XrTourSteps.SPOT_LEAST_DEG - 1.0, 60.0)
	# The stick alone brings it into the middle of the view.
	_user.look(0.0, 0.0)
	_rig().place_at(PackedFloat64Array([3.5, 0.0, -1000.0]), 0.0)
	_tour()._enter(_rig(), 0, 1)
	_settings.set_xr_smooth_turn(true)
	for frame in 200:
		if _aside_deg(_tour().world_marks().marks()[0]["at"]) < 5.0:
			break
		_mock.set_axis(_user.pointing(), XrInput.STICK, Vector2(-1.0, 0.0))
		_user.frames(1, 0.004)
	_mock.set_axis(_user.pointing(), XrInput.STICK, Vector2.ZERO)
	_user.frames(ceili(XrTourSteps.GAZE_S / TourUser.DT) + 1)
	_is_done(Step.LOOK)


## A place chosen on the panel turns the user along the track there: that is not the turn the step asks for. The user's own body is.
func test_a_place_on_the_panel_is_not_a_turn() -> void:
	_line = _bent()
	_enter()
	_start(Chapter.TRACK)
	_tour().skip(_rig())
	_tour().skip(_rig())
	_user.frames(30)
	var before := _rig().yaw()
	assert_bool(await _user.press_panel("Place2")).is_true()
	assert_float(absf(rad_to_deg(angle_difference(_rig().yaw(), before)))).is_greater(45.0)
	_waits(Step.TURN)
	_user.look(40.0, 0.0)
	_waits(Step.TURN)
	# Nor is a look aside, however far: the card asks for the stick.
	_user.look(100.0, 0.0)
	_user.frames(30)
	assert_int(_tour().step()).is_equal(Step.TURN)
	assert_str(_card().text()).is_not_equal("Well done.")
	_user.look(0.0, 0.0)
	_user.stick(Vector2(1.0, 0.0))
	_is_done(Step.TURN)


## The train started, and the stop after it skipped: when it rolls into the next stop by itself, nobody has sent it there.
func test_a_train_that_rolls_into_the_stop_was_not_sent_there() -> void:
	_enter()
	_start(Chapter.RIDE)
	_rig().set_mode(XrRig.Mode.CAB)
	_user.go_on()
	_user.hold(_user.pointing(), &"ax_button")
	_user.go_on()
	assert_bool(await _user.press_card("TourSkip")).is_true()
	assert_int(_tour().step()).is_equal(Step.NEXT_STOP)
	while _playback.station < 2700.0:
		_playback.seek_station(_playback.station + 5.0)
		_user.frames(1)
	assert_int(_tour().step()).is_equal(Step.NEXT_STOP)
	assert_str(_card().text()).is_not_equal("Well done.")
	# Sent, it counts, even when it has run on since.
	assert_bool(await _user.follow_hint("Place2")).is_true()
	_is_done(Step.NEXT_STOP)


## One double press of the button starts the train and stops it. The card that asks for the stop is not done by it: it was not there yet.
func test_a_double_press_is_a_start_and_no_stop() -> void:
	_enter()
	_start(Chapter.RIDE)
	_rig().set_mode(XrRig.Mode.CAB)
	_user.go_on()
	_user.frames(5)
	_user.hold(_user.pointing(), &"ax_button")
	_user.frames(10)
	_user.hold(_user.pointing(), &"ax_button")
	assert_bool(_playback.playing).is_false()
	_user.go_on()
	assert_str(_card().text()).contains("The train stands.")
	# Twice more, within the first second of the card.
	for press in 2:
		_user.hold(_user.pointing(), &"ax_button")
		_user.frames(5)
	_waits(Step.STOP)
	_user.hold(_user.pointing(), &"ax_button")
	_user.frames(5)
	_user.hold(_user.pointing(), &"ax_button")
	_is_done(Step.STOP)


## Whoever does the next thing while the card still says "Well done." has done it: Walk, and Start as well.
func test_a_deed_within_the_done_note_counts_for_the_next_step() -> void:
	_enter()
	_start(Chapter.RIDE)
	_rig().set_mode(XrRig.Mode.CAB)
	_user.frames(5)
	assert_str(_card().text()).is_equal("Well done.")
	_user.hold(_user.pointing(), &"ax_button")
	assert_bool(_playback.playing).is_true()
	_user.go_on()
	assert_bool(_playback.playing).is_true()
	_is_done(Step.START)
	assert_int(_tour().step()).is_equal(Step.STOP)
	_user.go_on()
	_user.hold(_user.pointing(), &"ax_button")
	_user.frames(2)
	assert_str(_card().text()).is_equal("Well done.")
	assert_bool(await _user.press_panel("Place2")).is_true()
	_user.go_on()
	_is_done(Step.NEXT_STOP)
	assert_int(_tour().step()).is_equal(Step.GET_OUT)
	assert_bool(await _user.follow_hint("Walk")).is_true()
	_is_done(Step.GET_OUT)
	_start(Chapter.RIDE)
	_rig().set_mode(XrRig.Mode.CAB)
	_user.go_on()
	for press in 2:
		_tour().skip(_rig())
	assert_bool(await _user.press_panel("Place1")).is_true()
	_user.frames(2)
	assert_str(_card().text()).is_equal("Well done.")
	_rig().set_mode(XrRig.Mode.WALK)
	_user.go_on()
	assert_str(_card().text()).is_not_equal("This step is done in the cab.")
	_is_done(Step.GET_OUT)
	assert_bool(_tour().is_chapter_done()).is_true()


# --- breaks ---

func test_the_headset_off_and_on_comes_back_to_the_same_step() -> void:
	_enter()
	_start(Chapter.TRACK)
	_tour().skip(_rig())
	_user.frames(2)
	_user.jump_to(_shows(XrTourMarks.RING)[0]["at"])
	_user.frames(10)
	assert_str(_card().note_text()).is_equal("5 m of 20 m")
	# On the desk, far from where the card stood.
	_rig().worn = false
	_mock.set_head(Transform3D(Basis(Vector3.UP, 2.0), Vector3(1.4, 0.75, 1.0)))
	_user.frames(300)
	assert_int(_tour().step()).is_equal(Step.JUMPS)
	_rig().worn = true
	_user.look(120.0, 0.0)
	_user.frames(2)
	assert_int(_tour().step()).is_equal(Step.JUMPS)
	assert_str(_card().note_text()).is_equal("5 m of 20 m")
	assert_float(absf(XrTourCard.angles_of(_mock.head(), _tour().card().position).x)).is_less(XrTourCard.AWAY_DEG)


## The runtime ended VR in the middle of a step, and VR goes on: the same step, with what it needs.
func test_a_vr_that_goes_on_goes_on_with_the_tour() -> void:
	_enter()
	_start(Chapter.MEASURE)
	assert_bool(await _user.follow_hint("Measure")).is_true()
	_user.go_on()
	assert_int(_tour().step()).is_equal(Step.RAILS)
	_session._leave(true)
	assert_bool(_tour().is_running()).is_false()
	assert_bool(_tour().card().visible).is_false()
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)
	_user.frames(3)
	assert_bool(_tour().is_running()).is_true()
	assert_int(_tour().step()).is_equal(Step.RAILS)
	assert_bool(_rig().is_measuring()).is_true()
	# The user's own Leave VR forgets it.
	_session.leave()
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)
	_user.frames(3)
	assert_bool(_tour().is_running()).is_false()


# --- the ways out, back and past ---

func test_end_and_leave_vr_are_one_press_away_on_every_card() -> void:
	for chapter: Chapter in XrTourChapters.STEPS:
		_enter()
		_start(chapter)
		assert_bool(await _user.press_card("TourEnd")).is_true()
		assert_bool(_tour().is_running()).is_false()
		assert_bool(_tour().card().visible).is_false()
		assert_dict(_tour().wanted()).is_empty()
		_start(chapter)
		await _user.press_card("TourLeave")
		assert_bool(_session.is_in_vr()).override_failure_message("Leave VR in chapter %d" % chapter).is_false()
		assert_bool(_tour().is_running()).is_false()


## Skip goes through every step of every chapter, and Back returns; a step whose work is not there offers the way to it, and never goes there
## by itself.
func test_skip_and_back_go_through_the_whole_tour() -> void:
	_enter()
	_start(Chapter.TRACK)
	var seen := {}
	for press in 60:
		seen[_tour().step()] = true
		if _tour().is_chapter_done():
			if _tour().chapter() == Chapter.COMFORT:
				break
			assert_bool(await _user.press_action(&"next")).is_true()
		else:
			assert_bool(await _user.press_card("TourSkip")).is_true()
	assert_bool(_tour().is_chapter_done()).is_true()
	assert_bool(_card().button("TourSkip").disabled).is_true()
	assert_int(seen.size()).is_greater(16)
	assert_bool(await _user.press_card("TourBack")).is_true()
	assert_int(_tour().step()).is_equal(Step.TEXT)
	assert_bool(await _user.press_card("TourBack")).is_true()
	assert_int(_tour().step()).is_equal(Step.SITTING)


func test_a_step_in_another_place_offers_the_way_there() -> void:
	_enter()
	_start(Chapter.RIDE)
	await _user.press_card("TourSkip")
	assert_int(_tour().step()).is_equal(Step.START)
	var before := _rig().anchor()
	_user.frames(300)
	assert_array(Array(_rig().anchor())).is_equal(Array(before))
	assert_str(_card().text()).is_equal("This step is done in the cab.")
	assert_bool(await _user.press_action(&"provide")).is_true()
	assert_int(_rig().mode).is_equal(XrRig.Mode.CAB)
	_user.frames(20)
	_user.hold(_user.pointing(), &"ax_button")
	_is_done(Step.START)


## A user who is quicker than the card: the text and Save within the second in which it still says that the text was chosen.
func test_a_markup_saved_at_once_is_not_lost() -> void:
	_enter()
	_start(Chapter.REMARK)
	_markup.set_on(true)
	_user.go_on()
	_point(_shows(XrTourMarks.RING)[0]["at"], Vector3.ZERO)
	_user.go_on()
	_rig().panel().ui().markup_page().choose_text("markup.note_for_later")
	_user.frames(3)
	_markup.save()
	_user.go_on()
	assert_int(_tour().step()).is_equal(Step.SAVE)
	for frame in 6:
		await get_tree().process_frame
	_is_done(Step.SAVE)
	assert_int(_tour().step()).is_equal(Step.SEE)


## A markup that is cancelled while its words are chosen has to be made again.
func test_a_cancelled_markup_goes_back_to_marking() -> void:
	_enter()
	_start(Chapter.REMARK)
	_markup.set_on(true)
	_user.go_on()
	_point(_shows(XrTourMarks.RING)[0]["at"], Vector3.ZERO)
	_user.go_on()
	assert_int(_tour().step()).is_equal(Step.FILL)
	_markup.cancel()
	_user.frames(2)
	assert_int(_tour().step()).is_equal(Step.MARK)


# --- where it is taken from, and what the desktop sees ---

func test_it_is_taken_from_the_welcome_and_from_help() -> void:
	_session.welcome_on_enter = true
	_enter()
	var ui := _rig().panel().ui()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("WelcomeTour"))).is_true()
	assert_bool(ui.guide_pages().is_chapters()).is_true()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("ChaptersBack"))).is_true()
	assert_bool(ui.guide_pages().is_welcome()).is_true()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("WelcomeTour"))).is_true()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("Chapter2"))).is_true()
	assert_bool(_rig().guide().is_open()).is_false()
	assert_int(_tour().chapter()).is_equal(Chapter.MEASURE)
	assert_bool(await _user.press_panel("TakeTour")).is_true()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("Chapter5"))).is_true()
	assert_int(_tour().chapter()).is_equal(Chapter.COMFORT)
	# Show me how ends the tour, and its five steps are what they were.
	assert_bool(await _user.press_panel("ShowMe")).is_true()
	assert_bool(_tour().is_running()).is_false()
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.STEPS)


## The markup of a tour that was left early can still be deleted, from the list of the chapters.
func test_the_list_offers_to_delete_the_tours_markup() -> void:
	_enter()
	var ui := _rig().panel().ui()
	_rig().guide().chapters(_rig())
	assert_bool(ui.button("ChaptersForget").visible).is_false()
	_rig().guide().leave_chapters(_rig())
	_start(Chapter.REMARK)
	_markup.set_on(true)
	_user.go_on()
	_point(_shows(XrTourMarks.RING)[0]["at"], Vector3.ZERO)
	_rig().panel().ui().markup_page().choose_text("markup.note_for_later")
	await _markup.save()
	_tour().end(_rig())
	assert_bool(await _user.press_panel("TakeTour")).is_true()
	assert_bool(await _user.press_on(_rig().panel(), ui.button("ChaptersForget"))).is_true()
	await _backend_answers()
	assert_bool(_review.there.is_empty()).is_true()
	assert_bool(ui.button("ChaptersForget").visible).is_false()


func test_the_mirror_says_which_step_it_is() -> void:
	_enter()
	var view: Control = auto_free(Control.new())
	add_child(view)
	var mirror: XrMirror = auto_free(XrMirror.new())
	mirror.setup(_viewport, view)
	_session._mirror = mirror
	_start(Chapter.RIDE)
	_session._process(TourUser.DT)
	assert_str(mirror.caption()).is_equal("Tour, The ride: Enter the cab")
	_tour().end(_rig())
	_session._process(TourUser.DT)
	assert_str(mirror.caption()).is_empty()
	_session._mirror = null


## The button that is lit on the controller is the one drawn on the card.
func test_the_card_draws_the_button_that_is_lit_in_the_hand(left: bool, test_parameters := [[false], [true]]) -> void:
	_enter(left)
	_start(Chapter.TRACK)
	_tour().skip(_rig())
	_user.frames(20)
	assert_str(String(_card().glyph().control())).is_equal(String(XrActions.STICK))
	assert_str(String(_card().glyph().side())).is_equal(String(_user.pointing()))
	_tour().skip(_rig())
	_tour().skip(_rig())
	_user.frames(20)
	assert_str(String(_card().glyph().control())).is_equal(String(XrActions.UPPER))
	assert_str(String(_card().glyph().side())).is_equal(String(_user.holding()))
	assert_dict(_tour().wanted()).is_equal({"control": XrActions.UPPER, "hand": XrActions.HOLDING})


## The limit of 40 draw calls (T-325, Limits): the tour's own card and marks, on top of the hands, the labels, the ray and the panel.
func test_the_tour_stays_within_the_draw_calls() -> void:
	_enter()
	_rig().labels().always = true
	for chapter: Chapter in [Chapter.TRACK, Chapter.MEASURE]:
		_start(chapter)
		_tour().skip(_rig())
		_rig().panel().to_wrist(true)
		_user.frames(20)
		var draws := 0
		for root: Node in [_rig(), _tour().world_marks()]:
			for node: Node in root.find_children("*", "VisualInstance3D", true, false):
				if not (node as VisualInstance3D).is_visible_in_tree():
					continue
				if node is Label3D:
					draws += 1 if (node as Label3D).outline_size == 0 else 2
				elif node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
					draws += (node as MeshInstance3D).mesh.get_surface_count()
		assert_int(draws).is_between(8, 40)


## What the tour adds to a frame of the headset, whose whole budget is 11 ms: the step's condition, the card and the marks.
func test_the_tours_frame_is_short() -> void:
	_enter()
	for chapter: Chapter in [Chapter.TRACK, Chapter.MEASURE]:
		_start(chapter)
		_tour().skip(_rig())
		_user.frames(20)
		var samples: Array = []
		for frame in 400:
			var began := Time.get_ticks_usec()
			_tour().update(_rig(), TourUser.DT)
			samples.append((Time.get_ticks_usec() - began) / 1000.0)
		TimingBudget.assert_within_budget(self, samples, 0.5, "the tour's frame in chapter %d" % chapter)


# --- what is readable and pressable ---

func _fits(ui: XrTourCardUi, what: String) -> void:
	await get_tree().process_frame
	await get_tree().process_frame
	var needed := (ui.get_node("Rows") as VBoxContainer).get_combined_minimum_size().y
	var room := XrTourCard.SIZE_PX.y - 2.0 * XrPanelStyle.MARGIN_PX
	assert_float(needed).override_failure_message("%s: %.0f px of %.0f" % [what, needed, room]).is_less_equal(room)


## The most a card at a chapter's end has to say: three chapters passed over, each for a reason of its own.
func test_the_longest_last_card_fits(locale: String, test_parameters := [["en"], ["cs"]]) -> void:
	TranslationServer.set_locale(locale)
	_enter(false, false, false)
	_no_rails = true
	Session.set_project_info({"project_id": "p-1", "name": "Dolní Lhota", "path": "user://a.coypub", "dirty": false, "read_only": true,
			"alignments": []})
	_session.bind_subject(null, null, _straight(_length))
	_start(Chapter.TRACK)
	while not _tour().is_chapter_done():
		assert_bool(await _user.press_card("TourSkip")).is_true()
	assert_int(_card().note_text().count("(")).is_equal(3)
	await _fits(_card(), "%s, the end" % locale)
	assert_bool(await _user.press_action(&"next")).is_true()
	_user.frames(2)
	assert_int(_card().note_text().count("(")).is_equal(3)
	await _fits(_card(), "%s, the next" % locale)
	Session.set_project_info({})


## Every card in both languages: its words have room, its texts are at least 1° high and its buttons at least 2.5° wide and high.
func test_every_card_fits_its_words(locale: String, test_parameters := [["en"], ["cs"]]) -> void:
	TranslationServer.set_locale(locale)
	var ui: XrTourCardUi = auto_free(XrTourCardUi.new())
	add_child(ui)
	for chapter: Chapter in XrTourChapters.STEPS:
		for step: Step in XrTourChapters.STEPS[chapter]:
			for variant: Array in [[true, true], [false, false]]:
				var facts := {
					"pointing": XrInput.RIGHT, "holding": XrInput.LEFT, "stop": "Kostelec nad Labem", "standing": variant[0],
					"measured": Fmt.length_m(1.506, 3), "inner": Fmt.length_m(1.435, 3), "middle": Fmt.length_m(1.507, 3), "object": variant[1],
				}
				var text := XrTourChapters.text_of(step, facts)
				assert_int(text.count(". ") + 1).override_failure_message("three sentences: %s" % text).is_less_equal(2)
				var actions: Array = []
				if XrTourChapters.CHOICES.has(step):
					actions = [[&"change", _rig().choice_texts()[XrTourChapters.CHOICES[step]]], [&"keep", tr("Keep this")]]
				elif step == Step.SEE:
					actions = [[&"keep", tr("Keep the markup")], [&"delete", tr("Delete the markup")]]
				ui.set_actions(actions)
				ui.set_button({"control": XrActions.GRIP, "hand": XrActions.BOTH}, XrInput.RIGHT)
				var note := ""
				if step == XrTourChapters.STEPS[chapter][0]:
					note = XrRig.reason_text(XrRig.CAB_NO_RUN)
				elif step == Step.RAILS:
					note = tr("That was %s. Set both points anew, straight across from rail to rail.") % Fmt.length_m(12.345, 3)
				elif step == Step.MARK:
					note = tr("That is the ground behind it. Press Cancel on the panel and aim at the frame, or Skip to keep this place.")
				elif step == Step.SEE:
					note = tr("The markup was not deleted. Try again, or keep it.") if variant[0] \
							else tr("Markups made by the tour: %s. Delete removes all of them.") % Fmt.count(12)
				ui.set_words("9 / 9", XrTourChapters.step_title(step), text, note)
				await _fits(ui, "%s %s" % [locale, Step.keys()[step]])
				for button: Button in ui.buttons():
					if not button.is_visible_in_tree():
						continue
					var wide := button.get_theme_font(&"font").get_string_size(button.text, HORIZONTAL_ALIGNMENT_LEFT, -1,
							button.get_theme_font_size(&"font_size")).x
					assert_float(wide).override_failure_message("'%s' needs %.0f px of %.0f" % [button.text, wide, button.size.x - 16.0]) \
							.is_less_equal(button.size.x - 16.0)
					assert_float(XrPanelStyle.degrees(minf(button.size.x, button.size.y))).is_greater_equal(XrPanelStyle.TARGET_DEG)
	for label in ui.labels():
		assert_float(XrPanelStyle.degrees(label.get_theme_font_size(&"font_size"))).is_greater_equal(XrPanelStyle.TEXT_DEG)

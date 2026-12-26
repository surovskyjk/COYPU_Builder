class_name VrTourCapture
extends VrFirstUseCapture
## The pictures of VR's tour (T-325, scenarios `vr_tour_1280` and its Czech twin): a [TourUser] takes all six chapters in the real app, with
## the project's own line, run, masts and review topics, and each chapter is pictured through the left eye at one of its steps. That every
## step ended by its deed is a check of the run.

const TOUR := "vr_tour"
const Chapter := XrTourChapters.Chapter
const Step := XrTourChapters.Step
## The ground where the user first stands may take this long to come.
const FIRST_GROUND_S := 60.0
## A deed the backend has a part in, a markup saved or deleted, is seen within this time.
const DEED_S := 30.0

var _user: TourUser
var _desktop_size: Array = []


## Coroutine. Runs the block `{time_s, station_m, tour}`: the run's moment, and where on the line the user is when the tour begins.
func run(block: Dictionary) -> void:
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_main.playback().seek(float(block["time_s"]))
	_session.welcome_on_enter = true
	_mock = MockXRInterface.register(true)
	_eye.setup(_session._viewport, null)
	_desktop_size = _seen_size()
	_user = TourUser.new(_rig, _mock, _main.get_tree())
	_user.after_frame = _main._xr_markup.update
	_idle()
	_session.enter()
	await _driver._frames(30)
	_rig.set_mode(XrRig.Mode.WALK)
	_rig.walk().place_beside_track(_rig, float(block["station_m"]))
	_rig.recentre()
	await _main.view_settle().wait_settled(FIRST_GROUND_S)
	await _settle()
	var ui := _rig.panel().ui()
	_point_at_panel("WelcomeTour")
	await _shot("vr_tour_welcome", _panel_centre())
	await _user.press_on(_rig.panel(), ui.button("WelcomeTour"))
	_point_at_panel("Chapter0")
	await _shot("vr_tour_chapters", _panel_centre())
	await _user.press_on(_rig.panel(), ui.button("Chapter0"))
	await _track()
	await _ride()
	await _measure()
	await _markup()
	await _model()
	await _comfort()
	_rig.tour().end(_rig)
	await _model_scales(float(block["station_m"]))
	await _enter_again()
	_session.leave()
	await _driver._frames(5)
	_check_size("vr_tour_left")
	MockXRInterface.unregister()


## The model on the table at two scales, the ground's low places included.
func _model_scales(station_m: float) -> void:
	_rig.set_mode(XrRig.Mode.TABLE)
	_rig.station_jump(station_m)
	_user.close_panel()
	_idle()
	_look(0.0, -34.0)
	for denominator: float in [500.0, 2000.0]:
		_rig.table_mode().set_denominator(_rig, denominator)
		await _settle()
		await _shot("vr_tour_model_%d" % int(denominator), HEAD + Vector3(0.0, -0.75, -0.7))


## Leaves VR and enters it again, twice: by the user's own Leave VR, and after the runtime ended it. Each entry has its picture.
func _enter_again() -> void:
	_session.welcome_on_enter = false
	for how: Array in [["vr_tour_second_entry", false], ["vr_tour_third_entry", true]]:
		if how[1]:
			_mock.end_session()
		else:
			_session.leave()
		await _driver._frames(20)
		await _driver._shot_png("%s_desktop" % how[0], TOUR)
		_check_size("%s_desktop" % how[0])
		if how[1]:
			_mock.start_session()  # the app goes on by itself
			await _driver._frames(5)
		if not _session.is_in_vr():
			_session.enter()
		await _driver._frames(30)
		_idle()
		await _settle()
		await _shot(how[0], HEAD + Vector3(0.0, -0.4, -3.0))


## What the desktop's 3D view is drawn at: the node's size and its picture's, which a click and the box must both agree with.
func _seen_size() -> Array:
	var view := _main.world_viewport() as SubViewport
	return [view.size, Vector2i(view.get_texture().get_size())]


func _check_size(shot: String) -> void:
	_driver._record_check(TOUR, "%s_size" % shot, _seen_size() == _desktop_size, {"size": str(_seen_size()), "before": str(_desktop_size)})


func _track() -> void:
	_idle()
	await _settle()
	await _shot("vr_tour_look", _between(_marked(0), 0.25))
	_user.look_at(_marked(0))
	_user.frames(40)
	await _done(Step.LOOK)
	_idle()
	await _settle()
	_look(4.0, -10.0)
	_aim(_user.pointing(), RIGHT_REST, Vector3(-0.02, -0.02, -1.0))
	_mock.set_axis(_user.pointing(), XrInput.STICK, Vector2(0.0, 1.0))
	# The manual's picture: the card as it is read, straight ahead, where the headset draws every pixel.
	var view := _main.world_viewport() as SubViewport
	var shading := view.vrs_mode
	view.vrs_mode = Viewport.VRS_DISABLED
	await _shot("vr_tour_jump", _between(_marked(0), 0.5))
	view.vrs_mode = shading
	await _driver._shot_png("vr_tour_mirror", TOUR)
	_aim(_user.pointing(), RIGHT_REST, Vector3(0.0, 1.0, -0.2))
	_mock.set_axis(_user.pointing(), XrInput.STICK, Vector2.ZERO)
	_user.frames(3)
	for index in 4:
		if _tour().step() != Step.JUMPS:
			break
		_user.jump_to(_tour().world_marks().marks()[index]["at"])
		_user.frames(2)
		if _tour()._done_left <= 0.0:
			await _settle()
	await _done(Step.JUMPS)
	_user.stick(Vector2(1.0, 0.0))
	await _done(Step.TURN)
	_user.hold(_user.holding(), &"by_button", 1.0)
	await _done(Step.RECENTRE)
	_idle()
	await _settle()
	await _shot("vr_tour_chapter_done", _card_centre())
	await _user.press_action(&"next")


func _ride() -> void:
	_idle()
	await _settle()
	_user.hold(_user.holding(), &"by_button")
	_grip(XrInput.LEFT, Vector3(-0.1, 1.2, -0.36))
	_user.frames(20)
	_point_at_panel("Cab")
	await _shot("vr_tour_enter", _between(_panel_centre(), 0.5))
	await _user.follow_hint("Cab")
	await _done(Step.ENTER)
	_idle()
	_look(6.0, -8.0)
	await _settle()
	await _shot("vr_tour_ride", _between(HEAD + Vector3(0.0, -0.4, -3.0), 0.45))
	_user.hold(_user.pointing(), &"ax_button")
	await _done(Step.START)
	_user.go_on()  # the stop counts from the second after its card came
	_user.hold(_user.pointing(), &"ax_button")
	await _done(Step.STOP)
	var next := _tour().steps()._next_stop()
	await _user.follow_hint(_rig.panel().ui().place_button(float(next.get("station_m", 0.0))))
	await _done(Step.NEXT_STOP)
	await _user.follow_hint("Walk")
	await _done(Step.GET_OUT)
	await _settle()
	await _user.press_action(&"next")


func _measure() -> void:
	_idle()
	await _settle()
	await _user.follow_hint("Measure")
	await _done(Step.TAKE_MEASURE)
	_user.close_panel()
	_idle()
	_look(8.0, -30.0)
	_user.aim_at(_marked(0))
	await _shot("vr_tour_rails", _between(_marked(0), 0.5))
	for index in 2:
		_user.aim_at(_marked(index))
		_user.frames(1)
		_user.pull()
		_user.rest()
		_user.frames(20 if index == 0 else 1)
	await _done(Step.RAILS)
	_idle()
	_look(8.0, -30.0)
	await _shot("vr_tour_measured", _between(HEAD + Vector3(0.0, -1.5, -1.6), 0.5))
	await _user.follow_hint("Clear")
	await _user.press_action(&"read")
	await _done(Step.CLEAR)
	await _user.press_action(&"next")


func _markup() -> void:
	_idle()
	await _settle()
	await _user.follow_hint("Markup")
	await _done(Step.TAKE_MARKUP)
	_user.close_panel()
	_idle()
	await _settle()
	var at := _marked(0)
	_driver._record_check(TOUR, "vr_tour_object", _tour().world_marks().marks()[0]["kind"] == XrTourMarks.FRAME, {})
	_user.aim_at(at)
	await _shot("vr_tour_mark", _between(at, 0.5))
	_user.pull()
	_user.rest()
	await _done(Step.MARK)
	var page := _rig.panel().ui().markup_page()
	if not _rig.panel().visible:
		_user.hold(_user.holding(), &"by_button")
	await _user.press_on(_rig.panel(), page.button_of(XrMarkupTool.QUESTION))
	await _user.press_on(_rig.panel(), page.button_of("markup.check_position"))
	await _done(Step.FILL)
	await _user.press_on(_rig.panel(), page.button("Save"))
	await _done(Step.SAVE)
	_user.close_panel()
	_idle()
	await _driver._frames(20)
	await _shot("vr_tour_saved", _between(at, 0.5))
	await _user.press_action(&"delete")
	await _done(Step.SEE)
	await _user.press_action(&"next")


func _model() -> void:
	_idle()
	await _settle()
	await _user.follow_hint("Table")
	await _done(Step.TABLE)
	_user.close_panel()
	await _settle()
	_idle()
	_look(4.0, -22.0)
	await _shot("vr_tour_model", _between(HEAD + Vector3(0.0, -0.75, -0.7), 0.5))
	_grips(false)
	await _done(Step.MOVE)
	_grips(true)
	await _done(Step.SCALE)
	_idle()
	_look(4.0, -22.0)
	await _shot("vr_tour_place", _between(HEAD + Vector3(0.0, -0.75, -0.7), 0.5))
	await _user.follow_hint("Walk")
	await _done(Step.WALK_THERE)
	await _user.press_action(&"next")


func _comfort() -> void:
	_idle()
	await _settle()
	var change := _tour().card().ui().action_button(&"change")
	if change == null:
		_driver._errors.append("vr_tour: the last chapter did not begin")
		return
	_user.aim_at(_tour().card().point_of(change.get_global_rect().get_center()))
	await _shot("vr_tour_comfort", _card_centre())
	for step: Step in [Step.TURNING, Step.EDGES, Step.SITTING, Step.TEXT]:
		await _user.press_action(&"keep")
		await _done(step)


func _tour() -> XrTour:
	return _rig.tour()


## The step's deed was seen; then the next one is there.
func _done(step: Step) -> void:
	_user.frames(1)
	var began := Time.get_ticks_msec()
	while _tour()._done_left <= 0.0 and Time.get_ticks_msec() - began < DEED_S * 1000.0:
		await _driver._frames(1)
	var seen: bool = _tour()._done_left > 0.0 and _tour().step() == step
	_driver._record_check(TOUR, "step_%s" % String(Step.keys()[step]).to_lower(), seen, {"card": _tour().card().ui().text(),
			"note": _tour().card().ui().note_text(), "lacks": _tour().steps().lacks(), "waited_ms": Time.get_ticks_msec() - began})
	_idle()
	_user.go_on()
	await _driver._frames(2)


## Hands before the user at waist height, the head level.
func _idle() -> void:
	_user.head = HEAD
	_rest()
	_look(0.0, -6.0)
	_user.frames(2)


func _settle() -> void:
	await _driver._frames(30)
	await _driver._wait_settled(TOUR)
	await _driver._frames(30)


func _marked(index: int) -> Vector3:
	return _user.tracking_of(_tour().world_marks().marks()[index]["at"])


func _card_centre() -> Vector3:
	return _tour().card().position


## The point between the card and `at` as the eyes see them, `part` of the way to `at`.
func _between(at: Vector3, part: float) -> Vector3:
	var to_card := (_card_centre() - HEAD).normalized()
	return HEAD + to_card.slerp((at - HEAD).normalized(), part)


## The grips hold the model, and one hand pulls it or both come apart.
func _grips(both: bool) -> void:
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

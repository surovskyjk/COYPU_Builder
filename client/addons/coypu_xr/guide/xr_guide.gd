class_name XrGuide
extends RefCounted
## The first minutes in VR (T-313, contract 3): the welcome on entering, and Show me how, five short steps that each wait for the user to
## do the thing itself: point and press, move, turn, open the panel, turn and scale the model on the table. Any step can be skipped and the
## whole ended, and the button that opens the panel leaves both.
##
## The rig calls [method update] once a frame. What a step waits for is what the user does, read from the rig itself (a teleport landed, the
## view turned, the panel closed and opened), never which button was pressed.

enum State { OFF, WELCOME, STEPS, CHAPTERS }
enum Step { PRESS, MOVE, TURN, PANEL, TABLE }

const STEP_COUNT := 5
## How long a step's done note stays before the next step.
const DONE_S := 1.2
## The table's step waits for this much turn, or this ratio of scale.
const TABLE_TURN_DEG := 10.0
const TABLE_SCALE := 1.15

var _state := State.OFF
var _step := Step.PRESS
var _done_left := 0.0
var _tried := false
var _closed_once := false
var _from := {}
var _from_welcome := false  # the chapters were opened there, and go back there


func state() -> State:
	return _state


func step() -> Step:
	return _step


func is_open() -> bool:
	return _state != State.OFF


## The control the present step waits for, and on which hand (a role of [XrActions]), for the light on the controller.
func wanted() -> Dictionary:
	if _state != State.STEPS:
		return {}
	match _step:
		Step.PRESS:
			return {"control": XrActions.TRIGGER, "hand": XrActions.POINTING}
		Step.MOVE, Step.TURN:
			return {"control": XrActions.STICK, "hand": XrActions.POINTING}
		Step.PANEL:
			return {"control": XrActions.UPPER, "hand": XrActions.HOLDING}
	return {"control": XrActions.GRIP, "hand": XrActions.BOTH}


## The welcome, in front of the user.
func welcome(rig: XrRig) -> void:
	_state = State.WELCOME
	rig.panel().ui().guide_pages().show_welcome(not rig.guide_offered(), rig.input().holding)
	rig.panel().place_in_room(rig.camera().transform, XrWristPanel.WELCOME_M)


## The list of the tour's chapters (T-325): in the welcome's place, or on the panel wherever it is.
## `trouble` is why the tour's markup could not be deleted, or "".
func chapters(rig: XrRig, trouble := "") -> void:
	if _state != State.CHAPTERS:
		_from_welcome = _state == State.WELCOME
	_state = State.CHAPTERS
	var tour := rig.tour()
	var rows: Array[Dictionary] = []
	for chapter: XrTourChapters.Chapter in XrTourChapters.STEPS:
		rows.append({"title": XrTourChapters.title_of(chapter), "missing": tour.missing(rig, chapter), "taken": tour.is_taken(chapter)})
	rig.panel().ui().guide_pages().show_chapters(rows, tour.steps().remarks().size(), trouble)


## Back from the chapters: to the welcome, or to the panel they were opened on.
func leave_chapters(rig: XrRig) -> void:
	if _from_welcome:
		welcome(rig)
	else:
		_state = State.OFF
		rig.panel().ui().guide_pages().close()


## Show me how, from its first step.
func start(rig: XrRig) -> void:
	rig.tour().end(rig)
	_state = State.STEPS
	rig.set_guide_offered()
	_begin(rig, Step.PRESS)


## Leaves the welcome or the steps, and lets the panel go back to the wrist.
func close(rig: XrRig) -> void:
	if _state == State.OFF:
		return
	_state = State.OFF
	rig.set_guide_offered()
	rig.panel().ui().guide_pages().close()
	rig.panel().to_wrist()


## The first step's button was pressed.
func try_pressed() -> void:
	_tried = true


## Goes to the next step, or ends after the last with the welcome, so that the user chooses where to go.
func next(rig: XrRig) -> void:
	if _state != State.STEPS:
		return
	if _step == Step.TABLE:
		welcome(rig)
		return
	_begin(rig, _step + 1 as Step)


func update(rig: XrRig, delta: float) -> void:
	if _state != State.STEPS:
		return
	if _done_left > 0.0:
		_done_left -= delta
		if _done_left <= 0.0:
			next(rig)
		return
	if _is_done(rig):
		_done_left = DONE_S
		rig.buzz(XrInput.LEFT, XrRig.BUZZ_DONE)
		rig.buzz(XrInput.RIGHT, XrRig.BUZZ_DONE)
		rig.panel().ui().guide_pages().show_step(_step, STEP_COUNT, title_of(_step), TranslationServer.translate("Well done."), false)


## The panel's button while the guide is open: the step about the panel wants it, and otherwise it leaves the guide, so that it always
## closes what stands in front of the user. Returns whether the guide took it.
func on_menu(rig: XrRig) -> bool:
	if _state == State.OFF:
		return false
	if _state == State.STEPS and _step == Step.PANEL:
		_closed_once = _closed_once or rig.panel().visible
		return false
	close(rig)
	return true


func _begin(rig: XrRig, wanted_step: Step) -> void:
	_step = wanted_step
	_done_left = 0.0
	_tried = false
	_closed_once = false
	match _step:
		Step.MOVE, Step.TURN:
			if rig.mode != XrRig.Mode.WALK:
				rig.set_mode(XrRig.Mode.WALK)
		Step.TABLE:
			rig.set_mode(XrRig.Mode.TABLE)
	_from = {
		"jumps": rig.walk().jump_count(), "turns": rig.turn_count(), "yaw": rig.table_mode().yaw(),
		"denominator": rig.table_mode().denominator(),
	}
	var pages := rig.panel().ui().guide_pages()
	pages.show_step(_step, STEP_COUNT, title_of(_step), text_of(_step, rig.input().holding), _step == Step.PRESS)
	# In the table's step the panel stands to the side: the table is straight ahead.
	rig.panel().place_in_room(rig.camera().transform, XrWristPanel.WELCOME_M, 38.0 if _step == Step.TABLE else 0.0)


func _is_done(rig: XrRig) -> bool:
	match _step:
		Step.PRESS:
			return _tried
		Step.MOVE:
			return rig.walk().jump_count() > int(_from["jumps"])
		Step.TURN:
			return rig.turn_count() > int(_from["turns"])
		Step.PANEL:
			return _closed_once and rig.panel().visible
		Step.TABLE:
			var ratio := rig.table_mode().denominator() / float(_from["denominator"])
			return absf(rad_to_deg(angle_difference(rig.table_mode().yaw(), float(_from["yaw"])))) >= TABLE_TURN_DEG \
					or maxf(ratio, 1.0 / ratio) >= TABLE_SCALE
	return false


static func title_of(which: Step) -> String:
	match which:
		Step.PRESS:
			return TranslationServer.translate("Point and press")
		Step.MOVE:
			return TranslationServer.translate("Move to a place")
		Step.TURN:
			return TranslationServer.translate("Turn")
		Step.PANEL:
			return TranslationServer.translate("Open the panel")
	return TranslationServer.translate("Turn and scale the model")


static func text_of(which: Step, holding: StringName = XrInput.LEFT) -> String:
	match which:
		Step.PRESS:
			return TranslationServer.translate("Point the ray at the button below and pull the trigger, under your index finger.")
		Step.MOVE:
			return TranslationServer.translate("Push the stick forward and hold it. Aim the arc at the ground, then let the stick go. Turning the stick chooses which way you will face.")
		Step.TURN:
			return TranslationServer.translate("Push the stick to the side, then let it go. Each push turns you by a fixed angle.")
		Step.PANEL:
			return TranslationServer.translate("Press the button %s, or the menu button, to close this panel. Press it again to open it at your wrist.") \
					% XrActions.control_name(XrActions.UPPER, holding)
	return TranslationServer.translate("Hold the grip buttons of both controllers. Move your hands apart to enlarge the model, and around each other to turn it.")

class_name XrTourSteps
extends RefCounted
## What each step of the tour waits for, needs and points out (T-325, contracts 1, 3 and 4). A step is done by what the user has done, read
## from the rig: a jump that landed farther along the line, a train the user started, a measurement across the two rails. Which button was
## pressed never counts, nor does time, nor what the app did by itself: a train that stands because the headset came off was not stopped,
## and one that rolls into the next stop was not sent there.

const Chapter := XrTourChapters.Chapter
const Step := XrTourChapters.Step
## How far the first chapter goes along the line, and how far apart its rings are: a jump reaches a ring from the one before.
const JUMPS_M := 20.0
const RING_EVERY_M := 5.0
## A jump that lands this near a ring has reached it.
const RING_REACHED_M := 1.5
## Looking at a thing: within this angle of the middle of the view, for this long.
const GAZE_DEG := 12.0
const GAZE_S := 0.3
const TURN_DEG := 14.0
## A press within this time after the card asked for it belongs to the one before: a train started and stopped by a double press.
const STOP_FROM_S := 1.0
## The marker of the first step: this high over the track, and as near as can be to the first angle from straight ahead. A user on a chair
## that does not turn reaches it, so it never lies past the second, nor nearer than the third, where nobody would have to look for it.
const SPOT_UP_M := 1.6
const SPOT_ASIDE_DEG := 45.0
const SPOT_MOST_DEG := 58.0
const SPOT_LEAST_DEG := 30.0
const SPOT_REACH_M := 10.0
## Where no track lies there, the marker hangs this far from the user.
const SPOT_AWAY_M := 4.0
## The next stop is at least this far from the train, and the train stands at it within the second length.
const STOP_AWAY_M := 50.0
const STOP_REACHED_M := 25.0
## The rails of a line whose track gives none.
const INNER_M := 1.435
const MIDDLE_M := 1.507
## A point is on a rail within this of its middle, and the two points lie straight across within the second length of each other's.
const ON_RAIL_M := 0.2
const ACROSS_M := 0.35
## The model has moved by this much of the room, turned by this much or been scaled by this ratio.
const MOVED_M := 0.03
const TABLE_TURN_DEG := 10.0
const TABLE_SCALE := 1.15
## To measure, the user stands this far from the track's middle and faces it: near enough that a ray on a rail meets it from above, not
## along its top.
const MEASURE_FROM_M := 1.6
## An object to mark stands this near the line, and the user this far from it along the line.
const OBJECT_ALONG_M := 9.0
const OBJECT_ASIDE_M := 12.0
const MARKED_M := 1.5
const RING_AHEAD_M := 4.0
## The card keeps the track this far ahead in sight in the cab.
const CAB_AHEAD_M := 40.0

## The mode each step is done in; a step that is not here works in any.
const MODES := {
	Step.LOOK: XrRig.Mode.WALK, Step.JUMPS: XrRig.Mode.WALK, Step.TURN: XrRig.Mode.WALK, Step.RECENTRE: XrRig.Mode.WALK,
	Step.START: XrRig.Mode.CAB, Step.STOP: XrRig.Mode.CAB, Step.NEXT_STOP: XrRig.Mode.CAB, Step.GET_OUT: XrRig.Mode.CAB,
	Step.TAKE_MEASURE: XrRig.Mode.WALK, Step.RAILS: XrRig.Mode.WALK, Step.TAKE_MARKUP: XrRig.Mode.WALK, Step.MARK: XrRig.Mode.WALK,
	Step.MOVE: XrRig.Mode.TABLE, Step.SCALE: XrRig.Mode.TABLE, Step.WALK_THERE: XrRig.Mode.TABLE,
}
## The panel's button each step asks for.
const PANEL_BUTTONS := {
	Step.ENTER: "Cab", Step.GET_OUT: "Walk", Step.TAKE_MEASURE: "Measure", Step.CLEAR: "Clear", Step.TAKE_MARKUP: "Markup",
	Step.TABLE: "Table", Step.WALK_THERE: "Walk",
}

## What a chapter needs and the project has not.
enum Lack { NOTHING, RUN, LINE, RAILS, PROJECT, WRITING }

var _rig: XrRig
var _markup: XrMarkupTool
var _review := Callable()  # () -> ReviewSession
var _objects := Callable()  # (at) -> [{id, at, size, basis}]
var _rails := Callable()  # (alignment id, station) -> {inner, middle}, empty for a line without rails

var _chapter := Chapter.TRACK
var _step := Step.LOOK
var _from := {}
var _was_there := false  # the step's own mode was on while it ran
var _gazed_s := 0.0
var _shown_s := 0.0  # how long the step has been asked for
var _kept_choice := false
var _since_deed := {}  # what [method _now] was when the step before was done
var _station := 0.0  # where the user or the chapter is along the line
var _way := 1.0  # along increasing chainages, or against them
var _side_m := 0.0
var _progress_m := 0.0
var _rings: Array[Dictionary] = []
var _fixed: Array[Dictionary] = []  # what a step points out that stays where it is
var _spot := {}
var _stop := {}
var _object := {}
var _measured := {}
var _topic := ""  # the topic of the present round
var _listed := ""  # the topic the project was seen to hold
var _made := PackedStringArray()  # every topic the tour made, until it is deleted
var _ours := false  # a markup saved now is the tour's
var _late := false  # the chapter is over, and a markup of it is still being saved
var _deleting := false
var _deleted := false
var _trouble := ""
var _marked := PackedFloat64Array()


func setup(markup: XrMarkupTool, review: Callable, objects: Callable, rails: Callable) -> void:
	_markup = markup
	_review = review
	_objects = objects
	_rails = rails
	if _markup != null and not _markup.finished.is_connected(_on_markup_finished):
		_markup.finished.connect(_on_markup_finished)


## Why `chapter` cannot be taken now, in a sentence, or "" when it can (contract 4).
func missing(rig: XrRig, chapter: Chapter) -> String:
	match _lack(rig, chapter):
		Lack.RUN:
			return XrRig.reason_text(XrRig.CAB_NO_RUN)
		Lack.LINE:
			return TranslationServer.translate("There is no line here. Load an alignment on the desktop first.")
		Lack.RAILS:
			return TranslationServer.translate("This line has no rails to measure between.")
		Lack.PROJECT:
			return TranslationServer.translate("Markups need an open project.")
		Lack.WRITING:
			return TranslationServer.translate("This project is open read-only, so no markup can be saved.")
	return ""


## [method missing] in a word or two, for a card that names several chapters.
func missing_in_short(rig: XrRig, chapter: Chapter) -> String:
	match _lack(rig, chapter):
		Lack.RUN:
			return TranslationServer.translate("no run")
		Lack.LINE:
			return TranslationServer.translate("no line")
		Lack.RAILS:
			return TranslationServer.translate("no rails")
		Lack.PROJECT:
			return TranslationServer.translate("no open project")
		Lack.WRITING:
			return TranslationServer.translate("open read-only")
	return ""


func _lack(rig: XrRig, chapter: Chapter) -> Lack:
	if chapter == Chapter.COMFORT:
		return Lack.NOTHING
	if chapter == Chapter.RIDE:
		return Lack.NOTHING if rig.mode_refusal(XrRig.Mode.CAB).is_empty() else Lack.RUN
	var line := rig.table()
	if line == null or line.row_count() < 2:
		return Lack.LINE
	if chapter == Chapter.MEASURE and _rail_sizes(line, line.station_start()).is_empty():
		return Lack.RAILS
	if chapter == Chapter.REMARK and _review_session() == null:
		return Lack.PROJECT
	if chapter == Chapter.REMARK and _is_read_only():
		return Lack.WRITING
	return Lack.NOTHING


## Whether the project was opened read-only. One saved as another file since is not: its path is a new one.
func _is_read_only() -> bool:
	var info := Session.project_info()
	return bool(info.get("read_only", false)) and info.get("path") == Session.project_state().get("path")


## Begins `chapter`: the user is put where it happens, which is what they pressed its button for, and the train stands. Answers the steps
## the project allows, and says in `left_out` why one is not among them. `stay` takes the user as they are: VR goes on after a break.
func begin_chapter(rig: XrRig, chapter: Chapter, left_out: PackedStringArray, stay := false) -> Array:
	_rig = rig
	_chapter = chapter
	_object = {}
	_measured = {}
	_topic = ""
	_trouble = ""
	_since_deed = {}
	if chapter == Chapter.REMARK:
		_ours = true
		_late = false
	if not stay:
		rig.pause_train()
	var steps: Array = (XrTourChapters.STEPS[chapter] as Array).duplicate()
	if chapter in [Chapter.TRACK, Chapter.MEASURE, Chapter.REMARK]:
		_stand(chapter, stay)
	if chapter == Chapter.TRACK and not _has_room():
		steps.erase(Step.JUMPS)
		left_out.append(TranslationServer.translate("This line is too short to jump along, so that step is left out."))
	if chapter == Chapter.RIDE:
		_stop = _next_stop()
		if _stop.is_empty():
			steps.erase(Step.NEXT_STOP)
			left_out.append(TranslationServer.translate("This run has no other stop, so that step is left out."))
	return steps


## Whether `step` has anything to do now: a user who is in the cab already is not asked to enter it.
func applies(step: Step) -> bool:
	match step:
		Step.ENTER:
			return _rig.mode != XrRig.Mode.CAB
		Step.TAKE_MEASURE:
			return not _rig.is_measuring()
		Step.CLEAR:
			return not _measured.is_empty()
		Step.TAKE_MARKUP:
			return not _markup.is_on()
		Step.MARK:
			return _markup.state() != XrMarkupTool.State.SAVING
		Step.FILL, Step.SAVE:
			return _topic.is_empty() and _is_markup_under_way()
		Step.SEE:
			return not _topic.is_empty() and not _is_gone() or not remarks().is_empty()
		Step.TABLE:
			return _rig.mode != XrRig.Mode.TABLE
	return true


## The present step was done now: whatever the user does while the card still says so belongs to the next one.
func deed_seen() -> void:
	_since_deed = _now()


## Begins `step`. What counts for it counts from now, or with `after_deed` from the moment the step before was done.
func begin(step: Step, after_deed := false) -> void:
	_step = step
	_gazed_s = 0.0
	_shown_s = 0.0
	_kept_choice = false
	_deleted = false
	_from = _since_deed if after_deed and not _since_deed.is_empty() else _now()
	_since_deed = {}
	_was_there = MODES.has(step) and int(_from["mode"]) == int(MODES[step])
	match step:
		Step.LOOK:
			_place_spot()
		Step.JUMPS:
			_lay_rings()
		Step.START:
			if not _has_done(XrRig.STARTED):
				_rig.pause_train()
		Step.NEXT_STOP:
			var next := _next_stop()  # the train may have run on since the chapter began
			if not next.is_empty() and not _is_sent_to_stop():
				_stop = next
		Step.RAILS:
			_measured = {}
			_fixed = _rail_marks()
		Step.MARK:
			_topic = ""
			_fixed = [_object if not _object.is_empty() else _ring_ahead()]


## What the user's deeds are counted from.
func _now() -> Dictionary:
	var walk := _rig.walk()
	var table := _rig.table_mode()
	var now := {
		"mode": _rig.mode, "jumps": walk.jump_count(), "teleports": walk.teleport_count(), "turned": _rig.comfort().turned,
		"focus": table.focus(), "table_yaw": table.yaw(), "denominator": table.denominator(),
	}
	for deed: StringName in [XrRig.RECENTRED, XrRig.STARTED, XrRig.STOPPED, XrRig.SENT]:
		now[deed] = _rig.deeds(deed)
	if _rig.is_measuring():
		now["measured"] = [_rig.measure().point_a(), _rig.measure().point_b()]
	return now


func _has_done(deed: StringName) -> bool:
	return _rig.deeds(deed) > int(_from[deed])


func _is_sent_to_stop() -> bool:
	return _has_done(XrRig.SENT) and not _stop.is_empty() and absf(_rig.sent_to() - float(_stop["station_m"])) <= STOP_REACHED_M


## One frame of the present step. Returns whether the user has done it.
func update(delta: float) -> bool:
	_shown_s += delta
	if MODES.has(_step) and _rig.mode == int(MODES[_step]):
		_was_there = true
	match _step:
		Step.LOOK:
			var seen := _rig.camera().transform
			var to := tracking_of(_spot["at"]) - seen.origin
			_gazed_s = _gazed_s + delta if rad_to_deg((-seen.basis.z).angle_to(to)) <= GAZE_DEG else 0.0
			return _gazed_s >= GAZE_S and _rig.mode == XrRig.Mode.WALK
		Step.JUMPS:
			return _jumped()
		Step.TURN:
			# By the stick, as the card asks: a look aside and a place chosen on the panel turn the user too, and are not it.
			return _rig.mode == XrRig.Mode.WALK and rad_to_deg(absf(_rig.comfort().turned - float(_from["turned"]))) >= TURN_DEG
		Step.RECENTRE:
			return _has_done(XrRig.RECENTRED)
		Step.ENTER:
			return _rig.mode == XrRig.Mode.CAB
		Step.START:
			return _has_done(XrRig.STARTED)
		Step.STOP:
			if _shown_s < STOP_FROM_S:
				_from[XrRig.STOPPED] = _rig.deeds(XrRig.STOPPED)
			return _has_done(XrRig.STOPPED)
		Step.NEXT_STOP:
			return _is_sent_to_stop() and _rig.mode == XrRig.Mode.CAB
		Step.GET_OUT, Step.WALK_THERE:
			return _was_there and _rig.mode == XrRig.Mode.WALK
		Step.TAKE_MEASURE:
			return _rig.is_measuring()
		Step.RAILS:
			return _measured_rails()
		Step.CLEAR:
			return _kept_choice
		Step.TAKE_MARKUP:
			return _markup.is_on()
		Step.MARK:
			return _is_marked()
		Step.FILL:
			return not _topic.is_empty() or not _rig.panel().ui().markup_page().text_key().is_empty()
		Step.SAVE:
			return not _topic.is_empty()
		Step.TABLE:
			return _rig.mode == XrRig.Mode.TABLE
		Step.MOVE:
			return _moved()
		Step.SCALE:
			var table := _rig.table_mode()
			var ratio := table.denominator() / float(_from["denominator"])
			return _was_there and (absf(rad_to_deg(angle_difference(table.yaw(), float(_from["table_yaw"])))) >= TABLE_TURN_DEG \
					or maxf(ratio, 1.0 / ratio) >= TABLE_SCALE)
		Step.SEE:
			if not _deleting and not _kept_choice and _is_gone() and remarks().is_empty():
				_deleted = true  # on the desktop, meanwhile
			return _kept_choice or _deleted
		Step.TURNING, Step.EDGES, Step.SITTING, Step.TEXT:
			return _kept_choice
	return false


## The step that has to be done again because its work is gone (a markup that was cancelled or not saved), or the present one.
func falls_back_to() -> Step:
	if _step in [Step.FILL, Step.SAVE] and _topic.is_empty() and not _is_markup_under_way():
		return Step.MARK
	return _step


## What the present step lacks, in a sentence, or "": the user has gone somewhere else, or put the tool away.
func lacks() -> String:
	if lacks_place():
		match int(MODES[_step]):
			XrRig.Mode.CAB:
				return TranslationServer.translate("This step is done in the cab.")
			XrRig.Mode.TABLE:
				return TranslationServer.translate("This step is done at the table.")
		return TranslationServer.translate("This step is done beside the track.")
	if _step == Step.RAILS and not _rig.is_measuring():
		return TranslationServer.translate("Measuring is off.")
	if _step == Step.MARK and not _markup.is_on():
		return TranslationServer.translate("Markups are off.")
	return ""


## Whether what is lacking is a place to be, and not a tool.
func lacks_place() -> bool:
	if _step in [Step.GET_OUT, Step.WALK_THERE] and _was_there and _rig.mode == XrRig.Mode.WALK:
		return false  # that is the deed
	return MODES.has(_step) and _rig.mode != int(MODES[_step])


## Gives the present step what it lacks: the user asked for it on the card.
func provide() -> void:
	if lacks_place():
		if int(MODES[_step]) == XrRig.Mode.WALK:
			_go_beside(_station)
		else:
			_rig.set_mode(MODES[_step])
	if _step == Step.RAILS:
		_rig.set_measuring(true)
	elif _step == Step.MARK:
		_markup.set_on(true)
	begin(_step)


## Something the user should know now: how far they have come, or why a measurement does not count.
func note() -> String:
	match _step:
		Step.JUMPS:
			return TranslationServer.translate("%s of %s") % [Fmt.length_m(clampf(_progress_m, 0.0, JUMPS_M), 0), Fmt.length_m(JUMPS_M, 0)]
		Step.RAILS:
			var tool := _rig.measure() if _rig.is_measuring() else null
			if tool != null and tool.has_measurement() and _is_new_measurement():
				return TranslationServer.translate("That was %s. Set both points anew, straight across from rail to rail.") \
						% Fmt.length_m(float(tool.result()["distance"]), 3)
			if tool != null and not tool.point_a().is_empty() and not tool.has_measurement():
				return TranslationServer.translate("The first point is set. Now the other rail.")
		Step.CLEAR:
			if not _rig.measure().has_measurement():
				return TranslationServer.translate("The measurement is cleared. Press Next to go on.")
		Step.MARK:
			if _markup.state() == XrMarkupTool.State.PENDING:
				return TranslationServer.translate("That is the ground behind it. Press Cancel on the panel and aim at the frame, or Skip to keep this place.")
			return _markup.error_reason()
		Step.SEE:
			if _trouble.is_empty() and remarks().size() > 1:
				return TranslationServer.translate("Markups made by the tour: %s. Delete removes all of them.") % Fmt.count(remarks().size())
			return _trouble
	return ""


## What the card says when the present step is done.
func done_text() -> String:
	if _step == Step.SEE:
		return TranslationServer.translate("The markup is deleted.") if _deleted \
				else TranslationServer.translate("The markup stays in the project.")
	return TranslationServer.translate("Well done.")


## What [method XrTourChapters.text_of] needs to know.
func facts() -> Dictionary:
	var said := {"pointing": _rig.input().pointing, "holding": _rig.input().holding}
	match _step:
		Step.STOP:
			var playback := _rig.playback()
			said["standing"] = playback == null or not is_instance_valid(playback) or not playback.is_playing()
		Step.NEXT_STOP:
			said["stop"] = String(_stop["name"])
		Step.CLEAR:
			said.merge(_measured)
		Step.MARK:
			said["object"] = not _object.is_empty()
		Step.SEE:
			said["deleting"] = _deleting
	return said


## The step's own buttons on the card, `[id, caption]` each.
func actions() -> Array:
	if _step == Step.SEE and _deleting:
		return []
	if _step == Step.SEE:
		return [[&"keep", TranslationServer.translate("Keep the markup")], [&"delete", TranslationServer.translate("Delete the markup")]]
	if _step == Step.CLEAR:
		return [[&"read", TranslationServer.translate("Next")]]
	if XrTourChapters.CHOICES.has(_step):
		return [[&"change", String(_rig.choice_texts()[XrTourChapters.CHOICES[_step]])], [&"keep", TranslationServer.translate("Keep this")]]
	return []


func act(id: StringName) -> void:
	match id:
		&"change":
			_rig.choose(XrTourChapters.CHOICES[_step])
		&"keep", &"read":
			_kept_choice = true
		&"delete":
			if await delete_remarks() == "" and _step == Step.SEE:
				_deleted = true
				_kept_choice = true


## The panel's button the present step asks for, or "" for none.
func panel_button() -> String:
	if _step == Step.NEXT_STOP:
		return _rig.panel().ui().place_button(float(_stop["station_m"]))
	if _step == Step.CLEAR and not _rig.measure().has_measurement():
		return ""
	return PANEL_BUTTONS.get(_step, "")


## The control the present step waits for: `{control, hand}`, or empty where the card's own buttons do it.
func wanted() -> Dictionary:
	var trigger := {"control": XrActions.TRIGGER, "hand": XrActions.POINTING}
	if _step == Step.CLEAR and not _rig.measure().has_measurement():
		return {}
	if PANEL_BUTTONS.has(_step) or _step in [Step.NEXT_STOP, Step.FILL, Step.SAVE]:
		return trigger if _rig.panel().visible else {"control": XrActions.UPPER, "hand": XrActions.HOLDING}
	match _step:
		Step.JUMPS, Step.TURN:
			return {"control": XrActions.STICK, "hand": XrActions.POINTING}
		Step.RECENTRE:
			return {"control": XrActions.UPPER, "hand": XrActions.HOLDING}
		Step.START, Step.STOP:
			return {"control": XrActions.LOWER, "hand": XrActions.POINTING}
		Step.RAILS, Step.MARK:
			return trigger
		Step.MOVE, Step.SCALE:
			return {"control": XrActions.GRIP, "hand": XrActions.BOTH}
	return {}


## What the present step points out in the world ([XrTourMarks]).
func marks() -> Array[Dictionary]:
	match _step:
		Step.LOOK:
			return [_spot]
		Step.JUMPS:
			return _rings
		Step.RAILS, Step.MARK:
			return _fixed
		Step.WALK_THERE:
			if _rig.mode == XrRig.Mode.TABLE:
				# The ring keeps its size in the room, a tenth of the one on the ground.
				return [{"kind": XrTourMarks.RING, "at": _rig.table_mode().focus(), "scale": _rig.table_mode().denominator() * 0.1}]
	return []


## The points (float64, base-relative) the card must not hide, the one to look at first: what is marked, the user's own marker, and the
## track ahead in the cab.
func to_see() -> Array[PackedFloat64Array]:
	var out: Array[PackedFloat64Array] = []
	for mark in marks():
		if bool(mark.get("dim", false)):
			continue
		var at: PackedFloat64Array = mark["at"]
		out.append(at)
		if mark["kind"] == XrTourMarks.FRAME:
			var half := XrTourMarks.half_height(mark["size"], mark["basis"])
			out.append(Origin.offset64(at, Vector3.UP, half))
			out.append(Origin.offset64(at, Vector3.DOWN, half))
	if _step == Step.SEE and _marked.size() == 3:
		out.append(_marked)
	if _rig.mode == XrRig.Mode.CAB and _rig.table() != null:
		out.append(_rig.table().position64_at(_lead() + CAB_AHEAD_M * _running()))
	return out


## Whether the first of [method to_see] is what the step is about, so that an arrow should lead to it.
func leads_the_eye() -> bool:
	return _step in [Step.LOOK, Step.JUMPS, Step.RAILS, Step.MARK, Step.SEE, Step.WALK_THERE]


## Whether the user points at what the step marks.
func is_pointed_at() -> bool:
	return _step in [Step.RAILS, Step.MARK]


## The base-relative point `at` in the tracking space.
func tracking_of(at: PackedFloat64Array) -> Vector3:
	return _rig.tracking_to_world().affine_inverse() * Origin.local_of(at)


## What a break must not lose: what was measured and marked. The rest is looked up again.
func keep() -> Dictionary:
	return {"measured": _measured, "topic": _topic, "marked": _marked, "object": _object, "stop": _stop}


func take_back(kept: Dictionary) -> void:
	_measured = kept["measured"]
	_topic = kept["topic"]
	_marked = kept["marked"]
	_object = kept["object"]
	_stop = kept["stop"]


## Puts the tools of `chapter` down: a trigger pulled later does not measure or mark.
func put_down(chapter: Chapter) -> void:
	if chapter == Chapter.MEASURE and _rig.is_measuring():
		_rig.set_measuring(false)
	elif chapter == Chapter.REMARK and _markup != null and is_instance_valid(_markup):
		_late = _markup.state() == XrMarkupTool.State.SAVING or _markup.is_listing()
		_ours = _late
		_markup.set_on(false)


## The topics the tour made that the project still has.
func remarks() -> PackedStringArray:
	var out := PackedStringArray()
	var session := _review_session()
	if session != null:
		for id in _made:
			if not session.summary(id).is_empty():
				out.append(id)
	return out


## Whether the project held the markup of this round and holds it no more.
func _is_gone() -> bool:
	var session := _review_session()
	if session == null or _topic.is_empty():
		return false
	if not session.summary(_topic).is_empty():
		_listed = _topic
		return false
	return _listed == _topic and session.is_list_read()


## Coroutine. Deletes every topic the tour made: the project is as it was before. Answers why it could not, in a sentence, or "".
func delete_remarks() -> String:
	if _deleting:
		return _trouble
	var session := _review_session()
	_trouble = ""
	_deleting = true
	var made := remarks()
	var is_read := true
	if session != null and made.is_empty() and not _made.is_empty():
		is_read = await session.refresh()  # a list that was not read after the save
		made = remarks()
	if session != null and made.is_empty() and is_read:
		_deleting = false
		_made.clear()
		_topic = ""
		return ""
	var envelope: IpcEnvelope = await session.delete_topics(made) if session != null and not made.is_empty() else null
	_deleting = false
	if envelope == null or envelope.type != "res":
		print("XrTour: the tour's markups were not deleted: %s" % (Messages.of_error(envelope.error) if envelope != null else "no answer"))
		_trouble = TranslationServer.translate("The markup was not deleted. Try again, or keep it.")
		return _trouble
	for id in made:
		_made.remove_at(_made.find(id))
	_topic = ""
	return ""


# --- the line, the rails and the objects ---

## Puts the user beside the track where `chapter` happens, clear of the train.
func _stand(chapter: Chapter, stay: bool) -> void:
	var line := _rig.table()
	_station = XrTourLine.station_near(line, _here())
	if not stay:
		_station = XrTourLine.clear_of_train(_rig, _station)
	if chapter == Chapter.REMARK and _objects.is_valid():
		for object: Dictionary in _objects.call(line.position64_at(_station)):
			var s := XrTourLine.project(line, object["at"], _station)
			if absf(XrTourLine.offset(line, object["at"], s)) > OBJECT_ASIDE_M or XrTourLine.clear_of_train(_rig, s) != s:
				continue
			_object = {"kind": XrTourMarks.FRAME}
			_object.merge(object)
			_station = maxf(s - OBJECT_ALONG_M, line.station_start())
			break
	if not stay:
		_go_beside(_station)


func _go_beside(station_m: float) -> void:
	if _rig.mode != XrRig.Mode.WALK:
		_rig.set_mode(XrRig.Mode.WALK)
	_rig.walk().place_beside_track(_rig, station_m)
	if _chapter == Chapter.MEASURE:
		_face_the_rails(station_m)
	elif _rig.table().station_end() - station_m < JUMPS_M + RING_EVERY_M and station_m - _rig.table().station_start() > JUMPS_M:
		# The end of the line is near: the user faces the other way along it.
		_rig.turn_about_head(PI)


func _face_the_rails(station_m: float) -> void:
	var line := _rig.table()
	var side := 1.0 if XrTourLine.offset(line, _here(), station_m) >= 0.0 else -1.0
	var spot := XrTourLine.across(line, station_m, side * MEASURE_FROM_M, 0.0)
	spot[1] = XrWalkMode.ground_below(_rig, spot, _rig.anchor()[1] - _rig.lift())
	_rig.walk().teleport_to(_rig, spot)
	var to_track := XrTourLine.forward(line, station_m).cross(Vector3.UP) * -side
	_rig.turn_about_head(angle_difference(_rig.head_yaw(), atan2(-to_track.x, -to_track.z)))


## Where the user is: the head, in the cab the train, and at the table what the model shows.
func _here() -> PackedFloat64Array:
	if _rig.mode == XrRig.Mode.TABLE:
		return _rig.table_mode().focus()
	return _rig.head_position64()


func _has_room() -> bool:
	var line := _rig.table()
	return maxf(line.station_end() - _station, _station - line.station_start()) >= JUMPS_M


func _facing_way() -> float:
	var along := XrTourLine.forward(_rig.table(), _station)
	var facing := Basis(Vector3.UP, _rig.head_yaw()) * Vector3.FORWARD
	return 1.0 if along.dot(facing) >= 0.0 else -1.0


func _place_spot() -> void:
	var line := _rig.table()
	_station = XrTourLine.project(line, _here(), _station)
	var head := _rig.camera().transform
	var ahead := Basis(Vector3.UP, XrSession.yaw_of(head.basis)) * Vector3.FORWARD
	var found := PackedFloat64Array()
	var best := INF
	for step in range(-20, 21):
		var at := XrTourLine.across(line, _station + SPOT_REACH_M * step / 20.0, 0.0, SPOT_UP_M)
		var away := rad_to_deg(ahead.angle_to(tracking_of(at) - head.origin))
		if away >= SPOT_LEAST_DEG and away <= SPOT_MOST_DEG and absf(away - SPOT_ASIDE_DEG) < best:
			best = absf(away - SPOT_ASIDE_DEG)
			found = at
	if found.is_empty():
		var aside := head.origin + ahead.rotated(Vector3.UP, deg_to_rad(SPOT_ASIDE_DEG)) * SPOT_AWAY_M
		found = Origin.render_to_base(_rig.tracking_to_world() * aside)
	_spot = {"kind": XrTourMarks.SPOT, "at": found}


## The rings from where the user stands: along the line the way they face, or the other way where the line ends.
func _lay_rings() -> void:
	var line := _rig.table()
	_station = XrTourLine.project(line, _here(), _station)
	_side_m = XrTourLine.offset(line, _here(), _station)
	_way = _facing_way()
	var end := _station + _way * JUMPS_M
	if end > line.station_end() or end < line.station_start():
		_way = -_way
	_progress_m = 0.0
	_rings = []
	var floor_y := _rig.anchor()[1] - _rig.lift()
	var level := line.position64_at(_station)[1]
	for index in roundi(JUMPS_M / RING_EVERY_M):
		var s := _station + _way * RING_EVERY_M * (index + 1)
		var at := XrTourLine.across(line, s, _side_m, 0.0)
		at[1] = XrWalkMode.ground_below(_rig, at, floor_y + line.position64_at(s)[1] - level)
		_rings.append({"kind": XrTourMarks.RING, "at": at, "dim": false})


## Whether the user's own jumps have brought them far enough along the line. A place chosen on the panel is no jump: the rings are laid
## again from there.
func _jumped() -> bool:
	var walk := _rig.walk()
	if _rig.mode != XrRig.Mode.WALK or walk.teleport_count() == int(_from["teleports"]):
		return false
	var by_jump := walk.jump_count() > int(_from["jumps"])
	_from["teleports"] = walk.teleport_count()
	_from["jumps"] = walk.jump_count()
	var line := _rig.table()
	var now := XrTourLine.project(line, _here(), _station + _way * _progress_m)
	var come := (now - _station) * _way
	if not by_jump:
		if absf(come - _progress_m) > RING_REACHED_M:
			_station = XrTourLine.station_near(line, _here())
			_lay_rings()
		return false
	_progress_m = come
	var rings := _rings.duplicate(true)
	for index in rings.size():
		rings[index]["dim"] = come >= RING_EVERY_M * (index + 1) - RING_REACHED_M and index < rings.size() - 1
	_rings = rings
	return come >= JUMPS_M - RING_REACHED_M


func _lead() -> float:
	var playback := _rig.playback()
	return playback.lead_station() if playback != null and is_instance_valid(playback) and playback.is_bound() else 0.0


## The way the run goes along the line, 1 or -1.
func _running() -> float:
	var playback := _rig.playback()
	var run: RunTable = playback.run_table() if playback != null and is_instance_valid(playback) else null
	return float(run.direction()) if run != null else 1.0


## The next stop of the run the train can go to, or without one the last behind it: `{name, station_m}`, or empty.
func _next_stop() -> Dictionary:
	var playback := _rig.playback()
	var run: RunTable = playback.run_table() if playback != null and is_instance_valid(playback) else null
	var best := {}
	var best_away := INF
	for stop: Dictionary in (run.stops() if run != null else []):
		var away := (float(stop["station_m"]) - _lead()) * _running()
		if absf(away) < STOP_AWAY_M:
			continue
		var rank := away if away > 0.0 else 1e9 - away
		if rank < best_away:
			best_away = rank
			var called := String(stop.get("name", ""))
			best = {"name": called if not called.is_empty() else TranslationServer.translate("Stop"), "station_m": float(stop["station_m"])}
	return best


func _rail_sizes(line: AlignmentTable, station_m: float) -> Dictionary:
	if not _rails.is_valid():
		return {"inner": INNER_M, "middle": MIDDLE_M}
	return _rails.call(line.alignment_id(), station_m)


func _rail_marks() -> Array[Dictionary]:
	var line := _rig.table()
	var half := float(_rail_sizes(line, _station).get("middle", MIDDLE_M)) * 0.5
	var out: Array[Dictionary] = []
	for side: float in [-1.0, 1.0]:
		out.append({"kind": XrTourMarks.STRETCH, "at": XrTourLine.across(line, _station, side * half, 0.0),
				"along": XrTourLine.forward(line, _station)})
	return out


func _is_new_measurement() -> bool:
	var tool := _rig.measure()
	return [tool.point_a(), tool.point_b()] != _from.get("measured", [])


## Whether a new measurement goes from one rail to the other, straight across the track.
func _measured_rails() -> bool:
	if not _rig.is_measuring() or not _rig.measure().has_measurement() or not _is_new_measurement():
		return false
	var line := _rig.table()
	var tool := _rig.measure()
	var sizes := _rail_sizes(line, _station)
	var half := float(sizes.get("middle", MIDDLE_M)) * 0.5
	var aside: Array[float] = []
	for point: PackedFloat64Array in [tool.point_a(), tool.point_b()]:
		aside.append(XrTourLine.offset(line, point, XrTourLine.project(line, point, _station)))
	var along := Origin.vector_of(Origin.diff64(tool.point_b(), tool.point_a())).dot(XrTourLine.forward(line, _station))
	if aside[0] * aside[1] >= 0.0 or absf(absf(aside[0]) - half) > ON_RAIL_M or absf(absf(aside[1]) - half) > ON_RAIL_M \
			or absf(along) > ACROSS_M:
		return false
	_measured = {
		"measured": Fmt.length_m(float(tool.result()["distance"]), 3), "inner": Fmt.length_m(float(sizes["inner"]), 3),
		"middle": Fmt.length_m(float(sizes["middle"]), 3),
	}
	return true


func _ring_ahead() -> Dictionary:
	var line := _rig.table()
	var at := XrTourLine.across(line, _station + RING_AHEAD_M * _facing_line(), XrTourLine.offset(line, _here(), _station), 0.0)
	at[1] = XrWalkMode.ground_below(_rig, at, _rig.anchor()[1] - _rig.lift())
	return {"kind": XrTourMarks.RING, "at": at}


func _facing_line() -> float:
	return 1.0 if _rig.table().station_end() - _station >= RING_AHEAD_M else -1.0


func _is_marked() -> bool:
	if _markup.state() != XrMarkupTool.State.PENDING:
		return false
	var pending := _markup.pending()
	_marked = pending["base"]
	if _object.is_empty() or not String(pending["entity_id"]).is_empty():
		return true
	var off := Origin.vector_of(Origin.diff64(_marked, _object["at"]))
	return off.length() <= (_object["size"] as Vector3).length() * 0.5 + MARKED_M


func _moved() -> bool:
	var table := _rig.table_mode()
	var input := _rig.input()
	var held := input.pressed(XrInput.LEFT, &"grip_click") or input.pressed(XrInput.RIGHT, &"grip_click")
	return _was_there and held and Origin.length64(Origin.diff64(table.focus(), _from["focus"])) >= MOVED_M * table.denominator()


func _is_markup_under_way() -> bool:
	return _markup.is_listing() or _markup.state() in [XrMarkupTool.State.PENDING, XrMarkupTool.State.SAVING]


func _on_markup_finished(topic_id: String) -> void:
	if topic_id.is_empty() or not _ours:
		return
	_topic = topic_id
	_made.append(topic_id)
	if _late:
		_ours = false


func _review_session() -> ReviewSession:
	return _review.call() if _review.is_valid() else null

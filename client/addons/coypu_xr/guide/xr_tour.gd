class_name XrTour
extends RefCounted
## The tour of VR (T-325): six short chapters that each let the user do one thing for real, on the project that is open. Every chapter can be
## taken alone and left at any moment. The words are [XrTourChapters]', what a step waits for is [XrTourSteps]', the card is [XrTourCard],
## and what is pointed out in the world [XrTourMarks].
##
## The rig calls [method update] once a frame. A step ends when the user has done it, and the hands feel a short tap. Nothing here moves the
## user: only a button of theirs does, the one that begins a chapter included. With the headset off the tour waits, and a VR that goes on
## after the runtime ended it goes on at the same step ([method keep], [method resume]).

const Chapter := XrTourChapters.Chapter
const Step := XrTourChapters.Step
## The done note stays this long before the next step's words.
const DONE_S := 1.0
## The words on the card and the marks are read again this often, besides whenever something happens.
const REFRESH_S := 0.1

var _steps := XrTourSteps.new()
var _card := XrTourCard.new()
var _marks: XrTourMarks
var _ground: XrTourGround  # in a project without ground (T-326)
var _running := false
var _finished := false  # the chapter's last card shows
var _chapter := Chapter.TRACK
var _list: Array = []  # the chapter's steps
var _index := 0
var _left_out := ""  # why a step or a chapter is not there, on the next card
var _done_left := 0.0
var _since := INF
var _was_off := false
var _did := 0  # how many of the chapter's steps the user has done
var _taken := {}  # chapter -> true once it was gone through with at least one step done


func card() -> XrTourCard:
	return _card


func steps() -> XrTourSteps:
	return _steps


## What the tour works with besides the rig: the markup tool, the review topics' session (`() -> ReviewSession`), the objects near a place
## that can be marked (`(at) -> Array` of `{id, at, size, basis}`, the best first) and a line's rails (`(alignment_id, station_m) ->
## {inner, middle}` in metres, empty for a line without rails).
func setup(markup: XrMarkupTool, review: Callable, objects: Callable, rails: Callable) -> void:
	_steps.setup(markup, review, objects, rails)


func is_running() -> bool:
	return _running


func chapter() -> Chapter:
	return _chapter


## Whether the chapter's last step is behind the user, and its closing card shows.
func is_chapter_done() -> bool:
	return _running and _finished


func step() -> Step:
	return _list[_index]


func is_taken(which: Chapter) -> bool:
	return _taken.has(which)


## Why `which` cannot be taken now, or "".
func missing(rig: XrRig, which: Chapter) -> String:
	return _steps.missing(rig, which)


## Begins at `which`. A chapter the project does not allow is not begun; the first of the rest is, and its card says why, for every one
## passed over.
func start(rig: XrRig, which: Chapter) -> void:
	if _running:
		_steps.put_down(_chapter)
	_lay_ground(rig)
	var first := _first_from(rig, which)
	_begin_chapter(rig, first, _why_not(rig, which, first))


## The first chapter from `which` on that can be taken now. The last one always can.
func _first_from(rig: XrRig, which: Chapter) -> Chapter:
	while which < XrTourChapters.COUNT - 1 and not missing(rig, which).is_empty():
		which = (which + 1) as Chapter
	return which


## Why the chapters from `which` up to `before` are passed over: the one reason they share in a sentence, or each one's in short, or "".
func _why_not(rig: XrRig, which: Chapter, before: Chapter) -> String:
	var titles := PackedStringArray()
	var in_short := PackedStringArray()
	var reasons := {}
	for passed in range(which, before):
		var title := XrTourChapters.title_of(passed as Chapter)
		titles.append(title)
		reasons[missing(rig, passed as Chapter)] = true
		in_short.append(TranslationServer.translate("%s (%s)") % [title, _steps.missing_in_short(rig, passed as Chapter)])
	if titles.is_empty():
		return ""
	if reasons.size() == 1:
		return TranslationServer.translate("%s: %s") % [", ".join(titles), reasons.keys()[0]]
	return TranslationServer.translate("Not possible here: %s.") % ", ".join(in_short)


func _begin_chapter(rig: XrRig, which: Chapter, why: String) -> void:
	var left_out := PackedStringArray()
	if not why.is_empty():
		left_out.append(why)
	_running = true
	_finished = false
	_did = 0
	_chapter = which
	_list = _steps.begin_chapter(rig, which, left_out)
	_left_out = "\n".join(left_out)
	_enter(rig, 0, 1)
	_place_card(rig)


## Leaves the tour: the card and the marks go, and the tools the tour had the user take are put down. What the user marked stays.
func end(rig: XrRig) -> void:
	if not _running:
		return
	_steps.put_down(_chapter)
	hide(rig)


## Takes the card away without touching anything else: VR ends, and goes on later perhaps.
func hide(rig: XrRig) -> void:
	_running = false
	_card.close()
	rig.panel().ui().set_hint("")
	if _marks != null and is_instance_valid(_marks):
		_marks.show_marks([])
	_take_ground(rig)


## Lays the made-up ground when the project has none. The user comes to stand on it.
func _lay_ground(rig: XrRig) -> void:
	var level := rig.collision().level_ground() if rig.collision() != null else null
	if level == null or not level.is_wanted() or (_ground != null and is_instance_valid(_ground)):
		return
	level.set_wavy(true)
	_ground = XrTourGround.new()
	_ground.visible = rig.mode != XrRig.Mode.TABLE
	_add_to_world(rig, _ground)
	_ground.lay(level, rig.head_position64())
	rig.stand_on_ground()


func _take_ground(rig: XrRig) -> void:
	if _ground == null:
		return
	if is_instance_valid(_ground):
		_ground.queue_free()
	_ground = null
	rig.collision().level_ground().set_wavy(false)
	rig.stand_on_ground()


## The made-up ground while it lies, or null.
func ground() -> XrTourGround:
	return _ground


## The next step, whether the present one is done or not.
func skip(rig: XrRig) -> void:
	if not _running or _finished:
		return
	_left_out = ""
	_enter(rig, _index + 1, 1, _done_left > 0.0)


func back(rig: XrRig) -> void:
	if not _running:
		return
	_left_out = ""
	var before := _before(_index if not _finished else _list.size())
	if before >= 0:
		_finished = false
		_enter(rig, before, -1)


## A button of the card's middle: the step's own, the way back to where the step is done, or the next chapter.
func act(rig: XrRig, id: StringName) -> void:
	if not _running:
		return
	match id:
		&"next":
			start(rig, mini(_chapter + 1, XrTourChapters.COUNT - 1) as Chapter)
		&"provide":
			_steps.provide()
			_place_card(rig)
		_:
			_steps.act(id)
	_since = INF


## The user came back to a good position: so does the card.
func on_recentred(rig: XrRig) -> void:
	if _running:
		_place_card(rig)


## The control the present step waits for, and on which hand, for the light on the controller; empty for none.
func wanted() -> Dictionary:
	if not _running or _finished or _done_left > 0.0 or not _steps.lacks().is_empty():
		return {}
	return _steps.wanted()


## Whether a pull of the trigger at the scene does nothing now: the rails are measured, and the card says so. Another point would begin a new
## measurement in the place of the one the next card is about.
func holds_trigger() -> bool:
	return _running and not _finished and _done_left > 0.0 and step() == Step.RAILS


## One line of where the user is, for the desktop's mirror (contract 6), or "".
func headline() -> String:
	if not _running:
		return ""
	if _finished:
		return TranslationServer.translate("Tour, %s: done") % XrTourChapters.title_of(_chapter)
	return TranslationServer.translate("Tour, %s: %s") % [XrTourChapters.title_of(_chapter), XrTourChapters.step_title(step())]


func update(rig: XrRig, delta: float) -> void:
	if not _running:
		return
	if _ground != null and not rig.collision().level_ground().is_wanted():
		_take_ground(rig)  # the user brought a terrain in meanwhile
	if _ground != null and is_instance_valid(_ground):
		_ground.visible = rig.mode != XrRig.Mode.TABLE  # the table shows the model alone
		if _ground.visible:
			_ground.follow(rig.head_position64())
	if not rig.worn:
		_was_off = true
		return
	if _was_off:
		_was_off = false
		_place_card(rig)
	if not _finished:
		_advance(rig, delta)
	_since += delta
	if _since >= REFRESH_S:
		_since = 0.0
		var why := _steps.missing(rig, _chapter)
		if not _finished and not why.is_empty():
			# The run was unbound, or the project closed, while the user was in the chapter.
			_left_out = why
			_finish()
		_refresh(rig)
	_card.update(rig.camera().transform, _keep_clear(rig), _free_side(rig), rig.pointer().is_on(_card), delta)
	_card.ui().set_way(_way(rig))


func _advance(rig: XrRig, delta: float) -> void:
	if _done_left > 0.0:
		_done_left -= delta
		if _done_left <= 0.0:
			_left_out = ""
			var again := _steps.falls_back_to()
			if again != step():
				_enter(rig, _list.find(again), 1)  # its work was lost while the card still praised it
			else:
				_enter(rig, _index + 1, 1, true)
		return
	if _steps.update(delta):
		_did += 1
		_steps.deed_seen()
		_done_left = DONE_S
		_since = INF
		rig.buzz(XrInput.LEFT, XrRig.BUZZ_DONE)
		rig.buzz(XrInput.RIGHT, XrRig.BUZZ_DONE)
		return
	var fallen := _steps.falls_back_to()
	if fallen != step():
		_enter(rig, _list.find(fallen), 1)


## Begins the step at `index`, or the first after it (`by` 1) or before it (-1) that has something to do; after the last, the chapter is
## done. `after_deed` counts for it what the user did since the step before was done.
func _enter(rig: XrRig, index: int, by: int, after_deed := false) -> void:
	_done_left = 0.0
	_since = INF
	while index >= 0 and index < _list.size() and not _steps.applies(_list[index]):
		index += by
	if index < 0:
		return
	if index >= _list.size():
		if _did > 0:
			_taken[_chapter] = true
		_finish()
		return
	_index = index
	_steps.begin(_list[index], after_deed)
	_refresh(rig)


func _finish() -> void:
	_finished = true
	_done_left = 0.0
	_since = INF
	_steps.put_down(_chapter)


## The step before `index` that has something to do, or -1.
func _before(index: int) -> int:
	var before := index - 1
	while before >= 0 and not _steps.applies(_list[before]):
		before -= 1
	return before


func _refresh(rig: XrRig) -> void:
	var ui := _card.ui()
	var where := TranslationServer.translate("Chapter %s of %s: %s") % [
		Fmt.count(_chapter + 1), Fmt.count(XrTourChapters.COUNT), XrTourChapters.title_of(_chapter)]
	if _finished:
		_refresh_finished(rig, where)
		return
	where = TranslationServer.translate("%s, step %s of %s") % [where, Fmt.count(_index + 1), Fmt.count(_list.size())]
	var lacks := _steps.lacks()
	var title := XrTourChapters.step_title(step())
	if _done_left > 0.0:
		ui.set_actions([])
		ui.set_button({}, rig.input().pointing)
		ui.set_words(where, title, _steps.done_text(), "")
	elif not lacks.is_empty():
		ui.set_actions([[&"provide", TranslationServer.translate("Take me there") if _steps.lacks_place() \
				else TranslationServer.translate("Switch it on")]])
		ui.set_button({}, rig.input().pointing)
		ui.set_words(where, title, lacks, _left_out)
	else:
		ui.set_actions(_steps.actions())
		ui.set_button(_steps.wanted(), rig.input().pointing)
		var note := _steps.note()
		ui.set_words(where, title, XrTourChapters.text_of(step(), _steps.facts()), note if _left_out.is_empty() else _left_out)
	ui.set_ways(_before(_index) >= 0, true)
	var under_way := _done_left <= 0.0 and lacks.is_empty()
	rig.panel().ui().set_hint(_steps.panel_button() if under_way else "")
	var shown: Array[Dictionary] = []
	if under_way:
		shown = _steps.marks()
	_show_marks(rig, shown)


## The chapter's last card: what comes next.
func _refresh_finished(rig: XrRig, where: String) -> void:
	var ui := _card.ui()
	var last := _chapter == XrTourChapters.COUNT - 1
	var title := TranslationServer.translate("This chapter ends here")
	if _left_out.is_empty():
		title = TranslationServer.translate("This chapter is done") if _did > 0 else TranslationServer.translate("You skipped this chapter")
	var notes := PackedStringArray([_left_out] if not _left_out.is_empty() else [])
	var next := _chapter
	if not last:
		next = _first_from(rig, (_chapter + 1) as Chapter)
		var why_not := _why_not(rig, (_chapter + 1) as Chapter, next)
		if not why_not.is_empty():
			notes.append(why_not)
	var text := TranslationServer.translate("That was the tour. Each chapter stays on the panel's Help page.") if last \
			else TranslationServer.translate("The next one is %s. Go on now, or take it later from the panel's Help page.") \
					% XrTourChapters.title_of(next)
	ui.set_actions([] if last else [[&"next", TranslationServer.translate("Next chapter")]])
	ui.set_button({}, rig.input().pointing)
	ui.set_words(where, title, text, "\n".join(notes))
	ui.set_ways(_before(_list.size()) >= 0, false)
	rig.panel().ui().set_hint("")
	_show_marks(rig, [])


func _show_marks(rig: XrRig, marks: Array[Dictionary]) -> void:
	if _marks == null or not is_instance_valid(_marks):
		if marks.is_empty():
			return
		_marks = XrTourMarks.new()
		_add_to_world(rig, _marks)
	_marks.show_marks(marks)


static func _add_to_world(rig: XrRig, node: Node3D) -> void:
	var world := Origin.world_node()
	(world if world != null and is_instance_valid(world) and world.is_inside_tree() else rig.get_parent()).add_child(node)


## The marks in the world, or null before the first.
func world_marks() -> XrTourMarks:
	return _marks


## The points of the tracking space the card keeps clear of. A panel that stands in the room is one of them.
func _keep_clear(rig: XrRig) -> PackedVector3Array:
	var out := PackedVector3Array()
	if not _finished:
		for at in _steps.to_see():
			var here := _steps.tracking_of(at)
			out.append(here)
			if _steps.is_pointed_at() and XrInput.has_pose(rig.input().pointing):
				# The ray goes there from the hand, not from the eyes: the card must not stop it on the way.
				var hand := rig.input().pose(rig.input().pointing, &"aim").origin
				out.append(hand + (here - hand).limit_length(XrTourCard.DISTANCE_M))
	var panel := rig.panel()
	if panel.visible and panel.is_placed():
		for x: float in [0.0, 0.5, 1.0]:
			out.append(panel.point_of(Vector2(XrPanelUi.SIZE_PX.x * x, XrPanelUi.SIZE_PX.y * 0.5)))
	return out


## The free hand's side: the one without the ray.
static func _free_side(rig: XrRig) -> float:
	return -1.0 if rig.input().holding == XrInput.LEFT else 1.0


func _place_card(rig: XrRig) -> void:
	_card.open_at(rig.camera().transform, _keep_clear(rig), _free_side(rig))


func _way(rig: XrRig) -> Vector2:
	if _finished or _done_left > 0.0 or not _steps.leads_the_eye() or not _steps.lacks().is_empty():
		return Vector2.ZERO
	var points := _steps.to_see()
	return XrTourCard.way_to(rig.camera().transform, _steps.tracking_of(points[0])) if not points.is_empty() else Vector2.ZERO


# --- a break ---

## Where the tour is, for a VR that goes on after the runtime ended it, or empty.
func keep() -> Dictionary:
	if not _running:
		return {}
	return {"chapter": _chapter, "step": step() if not _finished else -1, "did": _did, "steps": _steps.keep()}


## Goes on where [method keep] was, at the same step, with the user where they are.
func resume(rig: XrRig, kept: Dictionary) -> void:
	if kept.is_empty() or not missing(rig, kept["chapter"]).is_empty():
		return
	_lay_ground(rig)
	_running = true
	_finished = false
	_chapter = kept["chapter"]
	_did = kept["did"]
	_left_out = ""
	_list = _steps.begin_chapter(rig, _chapter, PackedStringArray(), true)
	_steps.take_back(kept["steps"])
	if int(kept["step"]) < 0:
		_index = _list.size() - 1
		_finish()
	else:
		_enter(rig, maxi(_list.find(kept["step"]), 0), 1)
	_place_card(rig)

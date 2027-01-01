class_name GuidedTour
extends Node
## The tutorial inside the app (T-323): it shows one step of a lesson at a time beside the control it is about, sees by itself when the
## step is done, and goes on. No step ends by a timer.
##
## It lives in the scene, and opening a project reloads the scene, so where the user is in a lesson is kept for the process
## ([member _run]) and picked up by the next scene's tour. The finished lessons are kept in the user's settings.
##
## The user's work is safe: a lesson works in the project it opened ([TourLessons], `works_in`), through [ProjectFiles], which asks
## about unsaved changes. When another project is open the card says so and does nothing until the user decides. [method may_touch] is that
## rule, and [TourRegistry] and the actions' waits ask it before anything is sent.

signal step_shown(lesson: String, step: int)
signal finished(lesson: String)

const REGION := &"tour"
const PILL_EDGE_PX := 12.0
const REST_MS := 300

## The lesson in progress: `lesson`, `step`, `base` (what the step's condition compares with), `armed` (the condition has been seen not to
## hold, so it ends the step when it does), `project` (the id of the project the lesson works in), `hidden`, `done` (all steps are),
## `before` (the user's settings as the lesson began).
static var _run := {}
static var _practice := ""  # the id of the project the lessons after the second go on with
static var _making := {}  # the practice project in the making: `project` is its id, "" until the app has made it

var _shell: UiShell
var _registry: TourRegistry
var _card := TourCard.new()
var _ring := TourRing.new()
var _dialog_ring: TourRing
var _pill := Button.new()
var _busy := false
var _dialogs: Array[Window] = []
var _opened_up: Window  # the dialog a step points into: the card beside it stays usable meanwhile
var _shifted: Window
var _scrolled_to: Control
var _placed_for := ""  # the lesson and step the card was last placed for
var _wanted_place := Vector2.INF
var _wanted_since := 0


func setup(shell: UiShell, registry: TourRegistry) -> void:
	name = "GuidedTour"
	_shell = shell
	_registry = registry
	_registry.guard = may_touch
	shell.add_child(_ring)
	shell.add_child(_card)
	_pill.name = "TourPill"
	_pill.top_level = true
	_pill.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_pill.tooltip_text = tr("Show the tutorial's card again")
	_pill.set_meta(UiShell.KEEPS_VIEW_FOCUS_META, true)
	_pill.pressed.connect(show_card)
	shell.add_child(_pill)
	_card.pressed.connect(_on_pressed)
	shell.focus_regions().register(REGION, _card, 6)
	shell.ribbon().help_menu().add_source(fill_menu, true)
	shell.start_page().set_tutorial(open_list)
	shell.start_page().visibility_changed.connect(_on_start_page_visibility)
	EventBus.project_changed.connect(_forget_closed_practice)
	EventBus.project_state_changed.connect(_forget_closed_practice)
	_forget_closed_practice()
	_hide_all()
	set_process(is_running())


func registry() -> TourRegistry:
	return _registry


func card() -> TourCard:
	return _card


func pill() -> Button:
	return _pill


## The ring in the main window, or the one in the dialog the step points into.
func ring() -> TourRing:
	return _dialog_ring if is_instance_valid(_dialog_ring) else _ring


static func is_running() -> bool:
	return not String(_run.get("lesson", "")).is_empty()


static func lesson_id() -> String:
	return _run.get("lesson", "")


## The step shown, counted from 0; the number of steps once all are done.
static func step_index() -> int:
	return _run.get("step", 0)


static func is_done() -> bool:
	return _run.get("done", false)


## The project `id` is the tutorial's own: the lessons after the second work in it.
static func adopt_practice(id: String) -> void:
	_practice = id


static func is_practice(id: String) -> bool:
	return not id.is_empty() and id == _practice


## The practice project is the tutorial's only as long as it is open: opened again later it is a project of the user's like any other.
func _forget_closed_practice() -> void:
	if Session.project_id() != _practice:
		_practice = ""


static func making() -> Dictionary:
	return _making


## The practice project is being made (`{"project": id}`), or no longer (`{}`). Ending the tour ends it too.
static func set_making(job: Dictionary) -> void:
	_making = job


## Whether the tour may send the open project a command: only the project this lesson opened, or the one the tour is making, and never while
## another project is on its way in. The one place where this is decided.
func may_touch() -> bool:
	var id := Session.project_id()
	return is_running() and not id.is_empty() and not _shell.project_files().is_busy() \
		and (id == String(_run.get("project", "")) or id == String(_making.get("project", "")))


func is_busy() -> bool:
	return _busy


# --- the list of lessons -------------------------------------------------------------------------------------

## The lessons in the Help menu, with a tick beside each finished one.
func fill_menu(menu: HelpMenu) -> void:
	menu.divide(tr("Tutorial"))
	var kept := _shell.settings().tour_finished()
	for lesson in TourLessons.all():
		var id := String(lesson["id"])
		menu.entry(lesson_label(lesson), TourLessons.shown(String(lesson["summary"])), start.bind(id), kept.has(id))
	if not kept.is_empty():
		menu.entry(tr("Forget the finished lessons"), tr("Take the ticks away. A lesson you are in goes on."), forget_finished)
	menu.divide()


static func lesson_label(lesson: Dictionary) -> String:
	return TranslationServer.translate("%s. %s · %s min") % [Fmt.count(TourLessons.number(lesson["id"])),
		TourLessons.shown(String(lesson["title"])), Fmt.count(int(lesson["minutes"]))]


## The Start card's *Tutorial*: the list of lessons under the button.
func open_list(button: Button) -> void:
	_note_offered()
	var popup := PopupMenu.new()
	popup.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	popup.name = "TourList"
	_shell.add_child(popup)
	var kept := _shell.settings().tour_finished()
	for lesson in TourLessons.all():
		if kept.has(String(lesson["id"])):
			popup.add_check_item(lesson_label(lesson))
			popup.set_item_checked(popup.item_count - 1, true)
		else:
			popup.add_item(lesson_label(lesson))
		popup.set_item_tooltip(popup.item_count - 1, TourLessons.shown(String(lesson["summary"])))
	popup.index_pressed.connect(func(index: int) -> void: start(String(TourLessons.all()[index]["id"])))
	popup.popup_hide.connect(popup.queue_free, CONNECT_DEFERRED)
	var at := button.get_screen_position() + Vector2(0.0, button.size.y)
	popup.popup(Rect2i(Vector2i(at), Vector2i(int(button.size.x), 0)))
	popup.set_focused_item(0)


func forget_finished() -> void:
	_shell.settings().set_tour_finished(PackedStringArray())
	_shell.settings().save()


## The offer on the Start card is made once: it is spent when the card goes, or when the list is opened.
func _on_start_page_visibility() -> void:
	if not _shell.start_page().visible and not Session.project_id().is_empty():
		_note_offered()


func _note_offered() -> void:
	if not _shell.settings().tour_offered():
		_shell.settings().set_tour_offered(true)
		_shell.settings().save()


# --- the course of a lesson ----------------------------------------------------------------------------------

func start(id: String) -> void:
	if TourLessons.lesson(id).is_empty():
		return
	_put_back()
	_run = {"lesson": id, "step": 0, "base": null, "armed": false, "project": "", "hidden": false, "done": false,
		"before": _registry.settings_now()}
	set_process(true)
	_enter(0)


func end() -> void:
	_put_back()
	_run = {}
	_making = {}
	_keep_for_restart("")
	_release_dialog()
	_hide_all()
	set_process(false)


## What the lesson changed that is the user's own, such as the look, goes back as the user leaves it. Until then the last step's result stays.
func _put_back() -> void:
	_registry.put_back(_run.get("before", {}))
	_run.erase("before")


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST and is_running():  # "before" is kept: the user may stay after all
		_registry.put_back(_run.get("before", {}))


## An ordinary start of the app: a step written down for a start in VR that never came is forgotten.
func forget_restart() -> void:
	if not is_running():
		_keep_for_restart("")


## Goes on with the lesson after the app has started again for VR, at the step that asked for it.
func resume_after_restart() -> void:
	var at := _shell.settings().tour_resume().split(":")
	if at.size() == 2 and int(at[1]) < TourLessons.steps(at[0]).size():
		start(at[0])
		_enter(int(at[1]))


## A step that starts the app again (`restarts`) is written down, since the process, and [member _run] with it, ends.
func _keep_for_restart(at: String) -> void:
	if _shell.settings().tour_resume() != at:
		_shell.settings().set_tour_resume(at)
		_shell.settings().save()


func next() -> void:
	if not is_running() or is_done():
		return
	# Skipping the step that opens the project adopts nothing: the lesson must not go on in the user's own project.
	if bool(current_step().get("opens", false)) and _registry.holds(String(current_step()["until"]), _run["base"]):
		_run["project"] = Session.project_id()
		if TourLessons.lesson(lesson_id()).get("works_in", "") == "practice":
			adopt_practice(Session.project_id())
	_enter(step_index() + 1)


func back() -> void:
	if is_running() and step_index() > 0:
		_run["done"] = false
		_enter(step_index() - 1)


## Coroutine. The app does the step itself. The step then ends as it does for the user: by its condition.
func show_me() -> void:
	var action := String(current_step().get("show_me", ""))
	if _busy or action.is_empty():
		return
	_busy = true
	_registry.refusal = ""
	Backend.meant_for_open_project = true
	await _registry.run(action)
	Backend.meant_for_open_project = false
	_busy = false


func hide_card() -> void:
	_run["hidden"] = true


func show_card() -> void:
	_run["hidden"] = false


func is_card_hidden() -> bool:
	return _run.get("hidden", false)


func current_step() -> Dictionary:
	var steps := TourLessons.steps(lesson_id())
	return steps[step_index()] if step_index() < steps.size() else {}


func _enter(index: int) -> void:
	_drop_dialog_ring()
	_dialogs.clear()
	_scrolled_to = null
	_registry.refusal = ""
	_run["step"] = index
	_run["armed"] = false
	if index >= TourLessons.steps(lesson_id()).size():
		_finish()
		return
	_run["base"] = _registry.baseline(String(current_step().get("until", "")))
	_keep_for_restart("%s:%s" % [lesson_id(), index] if bool(current_step().get("restarts", false)) else "")
	step_shown.emit(lesson_id(), index)
	if current_step().has("begin"):
		_registry.run(current_step()["begin"])
	_update()


func _finish() -> void:
	_keep_for_restart("")
	_run["done"] = true
	_run["hidden"] = false
	var kept := _shell.settings().tour_finished()
	if not kept.has(lesson_id()):
		kept.append(lesson_id())
		_shell.settings().set_tour_finished(kept)
		_shell.settings().save()
	finished.emit(lesson_id())
	_update()


## Whether the lesson has a project to work in: always up to the step that opens it, and then while that project is open. A lesson
## without such a step takes the open project when it is the right one.
func is_at_home() -> bool:
	var lesson := TourLessons.lesson(lesson_id())
	var kind := String(lesson.get("works_in", ""))
	if kind.is_empty():
		return true
	var steps: Array = lesson["steps"]
	var opener := -1
	for index in steps.size():
		if bool(steps[index].get("opens", false)):
			opener = index
	if step_index() <= opener:
		return true
	if String(_run["project"]).is_empty() and _registry.holds("in_" + kind):
		_run["project"] = Session.project_id()
	return not String(_run["project"]).is_empty() and _run["project"] == Session.project_id()


## Coroutine. Opens the project the lesson works in; [ProjectFiles] asks about unsaved changes first.
func prepare() -> void:
	if _busy:
		return
	_busy = true
	_run["project"] = ""
	await _registry.run("open_" + String(TourLessons.lesson(lesson_id()).get("works_in", "")))
	_busy = false


func _process(_delta: float) -> void:
	if not is_running():
		set_process(false)
		return
	_check_step()
	if is_running():
		_update()


func _check_step() -> void:
	if is_done() or not is_at_home():
		return
	var until := String(current_step().get("until", ""))
	if until.is_empty():
		return
	if not _registry.holds(until, _run["base"]):
		_run["armed"] = true
	elif _run["armed"]:
		next()


func _on_pressed(id: StringName) -> void:
	match id:
		TourCard.BACK:
			back()
		TourCard.SHOW_ME:
			show_me()
		TourCard.SKIP, TourCard.NEXT:
			next()
		TourCard.END:
			end()
		TourCard.HIDE:
			hide_card()
		TourCard.PREPARE:
			prepare()
		TourCard.NEXT_LESSON:
			start(TourLessons.after(lesson_id()))


## Escape hides the card. A tool, a dialog, the editing of a line and a panel that has the keys take Escape first, also while the card has
## the keys: the next Escape is the card's.
func _input(event: InputEvent) -> void:
	if _is_escape(event) and _card.is_visible_in_tree() and get_viewport().gui_get_focus_owner() != null \
			and _card.is_ancestor_of(get_viewport().gui_get_focus_owner()):
		hide_card()
		get_viewport().set_input_as_handled()
		_shell.focus_regions().focus(UiShell.REGION_VIEW)


func _unhandled_key_input(event: InputEvent) -> void:
	if _is_escape(event) and is_running() and not is_card_hidden():
		hide_card()
		get_viewport().set_input_as_handled()


static func _is_escape(event: InputEvent) -> bool:
	var key := event as InputEventKey
	return key != null and key.pressed and not key.echo and key.keycode == KEY_ESCAPE and key.get_modifiers_mask() == 0


# --- what is shown -------------------------------------------------------------------------------------------

func _update() -> void:
	if not is_running() or not _shell.is_visible_in_tree():
		return
	var window := _shell.size
	if is_card_hidden():
		_release_dialog()
		_hide_all()
		_place_pill()
		return
	_pill.hide()
	var home := is_at_home()
	var target := {"rect": Rect2(), "window": get_window(), "note": ""}
	if home and not is_done():
		target = _registry.find(current_step().get("targets", []), get_window())
	_scroll_to(target.get("control"))
	_card.show_model(_model(home, String(target["note"])))
	_card.show()
	_point(target, window)
	var here: Rect2 = target["rect"] if target["window"] == get_window() else Rect2()
	var needed := _card.needed_size()
	var dialogs := _open_dialogs(needed)
	var blocked := dialogs + _registry.clear_places()
	_card.size = needed
	_place_card(TourPlacement.place(window, here, needed, blocked, _registry.places_giving_way()), window, here, dialogs)


## The card goes to its place at once in a new step, and when it would cover the target or lie under a dialog. Otherwise it waits until the
## view has come to rest and the pointer is off it: a button must not go away from under a click.
func _place_card(place: Vector2, window: Vector2, here: Rect2, dialogs: Array[Rect2]) -> void:
	var now := Time.get_ticks_msec()
	if place != _wanted_place:
		_wanted_place = place
		_wanted_since = now
	var at := "%s:%s" % [lesson_id(), step_index()]
	var stays := at == _placed_for and Rect2(Vector2.ZERO, window).encloses(_card.get_rect()) \
		and TourPlacement.is_clear(_card.position, _card.size, here, dialogs)
	if stays and (now - _wanted_since < REST_MS or _card.is_pointed_at()):
		return
	_placed_for = at
	_card.position = place


## Everything the card says, from the state alone.
func _model(home: bool, note: String) -> Dictionary:
	var lesson := TourLessons.lesson(lesson_id())
	var steps: Array = lesson["steps"]
	var title := TourLessons.shown(String(lesson["title"]))
	var leave: Array = [_entry(TourCard.END, tr("End the tour"), tr("The Help menu starts it again"), false, true),
		_entry(TourCard.HIDE, tr("Hide"), tr("Hide the card (Esc). A small button brings it back."), false, true)]
	if is_done():
		var following := TourLessons.after(lesson_id())
		var on: Array = []
		if not following.is_empty():
			on.append(_entry(TourCard.NEXT_LESSON, tr("Next lesson: %s") % TourLessons.shown(String(TourLessons.lesson(following)["title"]))))
		return {"heading": tr("Tutorial · lesson %s of %s") % [Fmt.count(TourLessons.number(lesson_id())), Fmt.count(TourLessons.all().size())],
			"title": tr("“%s” is done") % title, "text": TourLessons.shown(String(lesson["end"])), "note": "", "actions": on,
			"always": [_entry(TourCard.BACK, tr("Back")), _entry(TourCard.END, tr("Close"), tr("The Help menu starts it again"))]}
	var heading := tr("%s · step %s of %s") % [title, Fmt.count(step_index() + 1), Fmt.count(steps.size())]
	if not home:
		return _prepare_model(heading, String(lesson["works_in"]), leave)
	var step := current_step()
	var until := String(step.get("until", ""))
	var requires := String(step.get("requires", ""))
	var blocked := not requires.is_empty() and not _registry.holds(requires)
	var already := not until.is_empty() and not bool(_run["armed"]) and not _registry.is_change(until) and _registry.holds(until, _run["base"])
	var actions: Array = [_entry(TourCard.BACK, tr("Back"), "", step_index() == 0)]
	if _registry.has_action(String(step.get("show_me", ""))) and not already:
		actions.append(_entry(TourCard.SHOW_ME, tr("Show me"), tr("The app does this step for you"), _busy or blocked))
	if until.is_empty() or already:
		actions.append(_entry(TourCard.NEXT, tr("Next")))
	else:
		actions.append(_entry(TourCard.SKIP, tr("Skip this step"), tr("Go on without doing it")))
	var said := note
	if blocked:
		said = TourLessons.named(_registry.missing_text(requires))
	elif already:
		said = tr("You have done this already.")
	elif not note.is_empty() and (_busy or _shell.project_files().is_busy()):
		said = ""  # a button that is off only while the app is at work says nothing about the step
	elif not note.is_empty():
		said = TourLessons.named(note)
	if not _registry.refusal.is_empty() and not blocked:
		said = _registry.refusal
	return {"heading": heading, "title": TourLessons.shown(String(step["title"])), "text": TourLessons.shown(String(step["text"])), "note": said,
		"warns": blocked or not _registry.refusal.is_empty(), "actions": actions, "always": leave}


## The card of a lesson whose project is not open: at its start, or because the user has opened another one.
func _prepare_model(heading: String, kind: String, leave: Array) -> Dictionary:
	var sample := kind == "sample"
	var text := tr("This lesson works in the sample, a real line with a train run. If a project is open, you are asked about its unsaved changes first.") if sample \
		else tr("This lesson works in a practice project: a short tram line that the app makes for you. If a project is open, you are asked about its unsaved changes first.")
	return {"heading": heading, "title": tr("A project to practise in"), "text": text,
		"note": tr("The app is making it. This takes a moment.") if _busy or _registry.holds("making_practice") else "",
		"actions": [_entry(TourCard.PREPARE, tr("Open the sample") if sample else tr("Make the practice project"), "",
			_busy or _registry.holds("making_practice"))], "always": leave}


static func _entry(id: StringName, text: String, tip := "", disabled := false, quiet := false) -> Dictionary:
	return {"id": id, "text": text, "tip": tip, "disabled": disabled, "quiet": quiet}


func _hide_all() -> void:
	_card.hide()
	_pill.hide()
	_ring.point_at(Rect2(), _shell.size)


func _place_pill() -> void:
	_pill.text = tr("Tutorial: step %s of %s") % [Fmt.count(mini(step_index() + 1, TourLessons.steps(lesson_id()).size())),
		Fmt.count(TourLessons.steps(lesson_id()).size())]
	_pill.show()
	_pill.reset_size()
	var free := Rect2(_shell.view_rect().position + _shell.free_view_rect().position, _shell.free_view_rect().size)
	if not free.has_area():
		free = Rect2(Vector2.ZERO, _shell.size)
	_pill.position = Vector2(free.end.x - _pill.size.x - PILL_EDGE_PX, free.position.y + PILL_EDGE_PX).round()


## The ring goes round the target, in the window the target is in.
func _point(target: Dictionary, window: Vector2) -> void:
	var at: Window = target["window"]
	if at == get_window():
		_drop_dialog_ring()
		# A dialog that a step left open keeps the card usable until it is closed.
		if is_instance_valid(_opened_up) and not _opened_up.visible:
			_release_dialog()
		_ring.point_at(target["rect"], window)
		return
	_ring.point_at(Rect2(), window)
	if _opened_up != at:
		_release_dialog()
		_opened_up = at
		# A dialog that takes every click would lock the card beside it; the step is about this dialog, so both can be used.
		if not at.has_meta(&"tour_exclusive"):
			at.set_meta(&"tour_exclusive", at.exclusive)
		at.exclusive = false
	if _dialog_ring == null:
		_dialog_ring = TourRing.new(false)
		at.add_child(_dialog_ring)
	_dialog_ring.point_at(target["rect"], Vector2(at.size))


func _drop_dialog_ring() -> void:
	if is_instance_valid(_dialog_ring):
		_dialog_ring.queue_free()
	_dialog_ring = null


func _release_dialog() -> void:
	_drop_dialog_ring()
	if is_instance_valid(_opened_up) and _opened_up.has_meta(&"tour_exclusive"):
		if _opened_up.visible:  # another dialog may take every click now, and a window has room for one such dialog
			var restore := _restore.bind(_opened_up)
			if not _opened_up.visibility_changed.is_connected(restore):
				_opened_up.visibility_changed.connect(restore, CONNECT_ONE_SHOT)
		else:
			_restore(_opened_up)
	_opened_up = null


static func _restore(dialog: Window) -> void:
	if dialog.has_meta(&"tour_exclusive"):
		dialog.exclusive = bool(dialog.get_meta(&"tour_exclusive"))
		dialog.remove_meta(&"tour_exclusive")


## The dialogs open over the window, in its pixels. The one the step points into is moved aside once when it leaves the card no room.
func _open_dialogs(needed: Vector2) -> Array[Rect2]:
	if _dialogs.is_empty():
		for window: Window in _shell.get_parent().find_children("*", "AcceptDialog", true, false):
			_dialogs.append(window)
	var out: Array[Rect2] = []
	for dialog in _dialogs:
		if not is_instance_valid(dialog) or not dialog.visible:
			continue
		var at := dialog_rect(dialog)
		if dialog == _opened_up and dialog != _shifted:
			_shifted = dialog
			var shift := TourPlacement.shift_of_dialog(_shell.size.x, at.position.x, at.size.x, needed.x)
			dialog.position.x += int(shift)
			at.position.x += shift
		out.append(at)
	return out


## A dialog's rectangle with its frame, in the main window's pixels.
func dialog_rect(dialog: Window) -> Rect2:
	var at := Vector2(dialog.get_position_with_decorations())
	if not dialog.is_embedded():
		at -= Vector2(get_window().position)
	return Rect2(at, Vector2(dialog.get_size_with_decorations()))


## A target inside a scrolling panel is scrolled into sight once, so the user can still scroll away.
func _scroll_to(control: Variant) -> void:
	if not is_instance_valid(control) or control == _scrolled_to:
		return
	# A panel that has just been filled has no layout yet, so this goes on until the control is seen.
	var there := true
	var target := control as Control
	var parent := target.get_parent()
	while parent != null:
		if parent is ScrollContainer:
			(parent as ScrollContainer).ensure_control_visible(target)
			there = TourRegistry.shown_rect(target).size.y >= minf(target.size.y, (parent as ScrollContainer).size.y) - 2.0
		parent = parent.get_parent()
	if there:
		_scrolled_to = target


func _exit_tree() -> void:
	Backend.meant_for_open_project = false  # a scene that goes while the app does a step never resumes that step
	_release_dialog()

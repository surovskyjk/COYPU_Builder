class_name TourLiveSuite
extends GdUnitTestSuite
## What the live tests of the tutorial's lessons share (T-323): the scene on a real backend, a pointer that goes through the window as the
## user's does, and the walk through a lesson. A lesson's test gives one real action for each step; the walk checks the card, does the
## action, and waits until the tour goes on by itself.

const WAIT_SEC := 60.0
## 1280 × 680 is the smallest window the app allows; the last size is that of the walk.
const SIZES: Array[Vector2i] = [Vector2i(1280, 680), Vector2i(1536, 864), Vector2i(1920, 1080), Vector2i(1280, 800)]
const MAIN_SCENE_PATH := "res://scene/main.tscn"
## What is clicked has stood still for so many frames and so long.
const STILL_FRAMES := 15
const STILL_MS := 200
const TRIES := 3

var main: Node
var reloads := 0
var discards := 0  # how often the unsaved-changes question was answered with "Don't Save"
var stays := false  # the user stays with the open project instead
var _opened := 0
var _previous_window := Vector2i.ZERO


func before() -> void:
	Session.set_project_info({"project_id": "", "alignments": []})
	GuidedTour.adopt_practice("")
	Backend.start()
	await until(func() -> bool: return Backend.state() == Backend.State.READY, IpcProcessSupervisor.startup_timeout_sec())
	_previous_window = get_window().size
	get_window().size = Vector2i(1280, 800)


func after() -> void:
	if is_instance_valid(main):
		tour().end()
		main.alignment_editor().leave()
		await frames(5)
		main.queue_free()
		await frames(5)
	get_window().size = _previous_window
	TranslationServer.set_locale("en")
	Session.selection().clear()
	Session._drop_project_caches()
	Session.set_import_coypu_result({})
	Session.view().set_look(ViewState.ENGINEERING)
	for entry: Dictionary in Session.layers().layers():  # the layers of the practice line's body outlive its scene
		var layer := String(entry.get("layer_id", ""))
		if layer == CorridorSurfaces.LAYER_ID or layer.begins_with(CorridorSurfaces.LAYER_PREFIX):
			Session.layers().undefine(layer)
	ProjectFiles.opened_run = {}
	ProjectFiles.made_new = ""
	GuidedTour.adopt_practice("")
	Origin.clear_base_point()
	Backend.shutdown()


func shell() -> UiShell:
	return main.shell()


func tour() -> GuidedTour:
	return main.tour().tour()


func until(condition: Callable, timeout_s := 0.0) -> bool:
	timeout_s = timeout_s if timeout_s > 0.0 else WAIT_SEC
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		if reloads > _opened:
			await reopen()
		if main != null and shell().project_files().prompt().visible:
			await frames(5)
			discards += 1
			for each: Node in shell().project_files().prompt().find_children("*", "Button", true, false):
				if (each as Button).text == (tr("Cancel") if stays else tr("Don't Save")):
					(each as Button).pressed.emit()
		await get_tree().process_frame
	return bool(condition.call())


func frames(count: int) -> void:
	for _frame in count:
		await get_tree().process_frame


func open_scene() -> void:
	main = (load(MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(main)
	main.shell().project_files().set_reload_override(func() -> void: reloads += 1)
	await until(func() -> bool: return main.shell().ribbon().button(Ribbon.CMD_DRAW_DESIGN) != null)


## The scene is made new when a project is opened, as `reload_current_scene` does in the app.
func reopen() -> void:
	_opened = reloads
	if is_instance_valid(main):
		main.queue_free()
	main = null
	await frames(2)
	await open_scene()


# --- the pointer and the keys --------------------------------------------------------------------------------

func button(at: Vector2, pressed: bool, index := MOUSE_BUTTON_LEFT, double := false) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = index
	event.pressed = pressed
	event.double_click = double
	event.position = at
	event.global_position = at
	get_viewport().push_input(event)


func move(at: Vector2, relative := Vector2.ZERO, mask := 0) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	motion.relative = relative
	motion.button_mask = mask
	get_viewport().push_input(motion)
	await get_tree().process_frame


func click_at(at: Vector2, double := false) -> void:
	await move(at)
	button(at, true, MOUSE_BUTTON_LEFT, double)
	button(at, false)
	await get_tree().process_frame


func drag(from: Vector2, by: Vector2, index: MouseButton, mask: int) -> void:
	await move(from)
	button(from, true, index)
	for step in 10:
		await move(from + by * (step + 1) / 10.0, by / 10.0, mask)
	button(from + by, false, index)
	await get_tree().process_frame


func key(code: Key) -> void:
	for pressed: bool in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.physical_keycode = code
		event.pressed = pressed
		get_viewport().push_input(event)
	await get_tree().process_frame


## Types `text` into the control that has the keys.
func type_text(text: String) -> void:
	for character in text:
		var event := InputEventKey.new()
		event.unicode = character.unicode_at(0)
		event.pressed = true
		get_viewport().push_input(event)
		await get_tree().process_frame


## Clicks `control` as the user does: once it stands still, and again when it moved away under the pointer.
func press(control: Control) -> void:
	assert_bool(control != null and control.is_visible_in_tree()).append_failure_message("%s is not shown" % control).is_true()
	if control == null or not control.is_visible_in_tree():
		return
	if control.get_window() != get_window():
		await _click_dialog(control.get_screen_position() + control.size * 0.5)
		return
	var path := control.get_path()
	var under := ""
	for time in TRIES:
		control = await _stood_still(path)
		if control == null or not control.is_visible_in_tree():
			fail("%s went away before the click" % path)
			return
		var got := [not control is BaseButton]
		if control is BaseButton:
			(control as BaseButton).pressed.connect(func() -> void: got[0] = true)
		await click_at(control.get_global_rect().get_center())
		if got[0]:
			return
		under = str(get_viewport().gui_get_hovered_control())
		print("tour test: the click %s of %s did not reach %s, the pointer is on %s" % [time + 1, TRIES, path, under])
	fail("%s did not get the click, the pointer is on %s" % [path, under])


## What is at `path` once it has stood still. The tutorial's card goes to a new place when its step's target comes into view, and makes its
## buttons new when they change. Frames alone are no measure: on a fast computer without a window many of them pass in a moment.
func _stood_still(path: NodePath) -> Control:
	var at := Vector2.INF
	var still := 0
	var since := Time.get_ticks_msec()
	var last := since + 5000
	var found: Control = null
	while (still < STILL_FRAMES or Time.get_ticks_msec() - since < STILL_MS) and Time.get_ticks_msec() < last:
		await get_tree().process_frame
		found = get_node_or_null(path) as Control
		var now := found.global_position if found != null else Vector2.INF
		still = still + 1 if now == at else 0
		if now != at:
			since = Time.get_ticks_msec()
		at = now
	return found


## A dialog is a window of its own, so its clicks go the way the system delivers them: at the screen point, where the pointer is warped.
func _click_dialog(at: Vector2) -> void:
	Input.warp_mouse(at)
	await frames(3)
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await frames(2)
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = pressed
		event.position = at
		event.global_position = at
		Input.parse_input_event(event)
		await frames(2)


## Presses a ribbon command, opening its tab first.
func command(id: StringName) -> void:
	var ribbon := shell().ribbon()
	var tab := ribbon.tab_of(id)
	if ribbon.active_tab() != tab:
		await press(ribbon.tab_button(tab))
		assert_bool(await until(func() -> bool: return ribbon.active_tab() == tab, 5.0)).append_failure_message("the tab %s did not open" % tab).is_true()
		await frames(3)
	await press(ribbon.button(id))


## Clicks the item of an open menu whose text begins with `text`: the pointer goes down the menu until the item under it is that one.
func choose(popup: PopupMenu, text: String) -> void:
	assert_bool(await until(func() -> bool: return popup.visible, 5.0)).append_failure_message("the menu with %s did not open" % text).is_true()
	await frames(5)
	var wanted := range(popup.item_count).filter(func(index: int) -> bool: return popup.get_item_text(index).begins_with(text))
	assert_array(wanted).append_failure_message("no item %s" % text).is_not_empty()
	var seen := {}
	for y in range(6, popup.size.y, 6):
		var at := Vector2(popup.position) + Vector2(40.0, y)
		Input.warp_mouse(at)
		var motion := InputEventMouseMotion.new()
		motion.position = at
		motion.global_position = at
		motion.relative = Vector2(0.0, 6.0)  # a menu takes no notice of a pointer that stands still, by either measure
		motion.velocity = Vector2(0.0, 60.0)
		Input.parse_input_event(motion)
		await frames(2)
		seen[popup.get_focused_item()] = y
		if not wanted.is_empty() and popup.get_focused_item() == wanted[0]:
			await _click_dialog(at)
			await frames(5)
			return
	fail("the pointer did not reach the item %s, number %s, in %s: it was on %s" % [text, wanted, Rect2i(popup.position, popup.size), seen])


## Clicks the first line of a list, twice for a double click.
func click_row(tree: Tree, row: TreeItem, double := false) -> void:
	tree.scroll_to_item(row)
	await frames(3)
	var at := tree.global_position + tree.get_item_area_rect(row, 0).get_center() - Vector2(0.0, tree.get_scroll().y)
	await click_at(at)
	if double:
		await click_at(at, true)


## The middle of what the ring goes round, once it has stood still: the view and the docks may still be moving to their places.
func ring_centre() -> Vector2:
	var seen := Rect2()
	var still := 0
	var since := Time.get_ticks_msec()
	while still < STILL_FRAMES or Time.get_ticks_msec() - since < STILL_MS:
		await get_tree().process_frame
		still = still + 1 if tour().ring().pointed_at() == seen else 0
		if still == 0:
			since = Time.get_ticks_msec()
		seen = tour().ring().pointed_at()
	return seen.get_center()


## Presses the button `id` of the tutorial's card once it can be pressed and has stood still: a step that has just come moves the card beside
## its target, and a click where the button was a frame ago goes past it.
func press_card(id: StringName) -> void:
	await _stands_still(func() -> Rect2:
		var button := tour().card().button(id)
		return button.get_global_rect() if button != null and button.is_visible_in_tree() and not button.disabled else Rect2())
	await press(tour().card().button(id))


## Waits until `place` gives the same rectangle, and not an empty one, for 15 frames.
func _stands_still(place: Callable) -> void:
	var watched := {"at": Rect2(), "still": 0}
	await until(func() -> bool:
		var at: Rect2 = place.call()
		watched["still"] = int(watched["still"]) + 1 if at.has_area() and at == watched["at"] else 0
		watched["at"] = at
		return int(watched["still"]) >= 15)


func view_centre() -> Vector2:
	return shell().view_rect().position + shell().free_view_rect().get_center()


## Clicks what the target `name` finds, when it is shown.
func press_target(name: String) -> void:
	await _stands_still(func() -> Rect2: return tour().registry().find([name], get_window())["rect"])
	var found: Dictionary = tour().registry().find([name], get_window())
	if (found["rect"] as Rect2).has_area():
		await click_at((found["rect"] as Rect2).get_center())
		await frames(10)


## Presses the tab of the bottom panel that the target `name` rings. Where the row has no room for the tab, its menu opens, and the tab is
## chosen there.
func press_tab(name: String, title: String) -> void:
	await press_target(name)
	var popup := main.shell().more_tabs().get_popup() as PopupMenu
	if not popup.visible:
		return
	for index in popup.item_count:
		if popup.get_item_text(index) == title:
			await click_at(Vector2(popup.position) + Vector2(popup.size) * Vector2(0.5, (index + 0.5) / popup.item_count))
			await frames(10)
			return


## The card of `lesson` offers to make the practice project, and its button makes it, with the line and its body.
func make_practice(lesson: String) -> void:
	tour().start(lesson)
	await frames(10)
	var made := tour().card().button(TourCard.PREPARE)
	assert_object(made).append_failure_message("no offer to make the project: %s" % tour().card().shown_model()).is_not_null()
	if made == null:
		return
	await press(made)
	assert_bool(await until(func() -> bool: return tour().registry().holds("in_practice"), WAIT_SEC * 3.0)) \
		.append_failure_message("the practice project was not made: %s" % shell().status_message_text()).is_true()
	assert_bool(tour().registry().holds("corridor.built")).append_failure_message("the practice line has no body").is_true()


## The amounts in the table of quantities, by code.
func amounts() -> Dictionary:
	var table := main.quantities_editor().panel().table() as Tree
	var out := {}
	var row := table.get_root().get_first_child()
	while row != null:
		out[row.get_text(0)] = row.get_text(2).replace(" ", "").to_float()
		row = row.get_next_in_tree()
	return out


# --- the walk through a lesson -------------------------------------------------------------------------------

## Starts `lesson` and goes through it. `actions` has one Callable for each step's id. With `shown` the app does every step that offers
## *Show me*, and the actions do the others. `sizes` also tries the card in every window size.
func walk(lesson: String, actions: Dictionary, shown := false, sizes := true) -> void:
	tour().start(lesson)
	var steps := TourLessons.steps(lesson)
	for index in steps.size():
		var step: Dictionary = steps[index]
		var id := String(step["id"])
		assert_int(GuidedTour.step_index()).append_failure_message("%s is not the step shown" % id).is_equal(index)
		if is_failure():
			return
		await frames(20)
		check_card(id)
		if shown and sizes:
			await _check_sizes(id)
		var known := {"over": false}
		if shown and step.has("show_me"):
			await press_card(TourCard.SHOW_ME)
		elif step.has("until"):
			assert_bool(actions.has(id)).append_failure_message("no action for the step %s" % id).is_true()
			if not actions.has(id):
				return
			await (actions[id] as Callable).call()
		else:
			await press_card(TourCard.NEXT)
		known["over"] = await until(func() -> bool: return GuidedTour.step_index() == index + 1, WAIT_SEC * 2.0)
		assert_bool(known["over"]).append_failure_message("the tour did not go on after %s/%s. Card: %s Status: %s" % [lesson, id,
			tour().card().shown_model(), shell().status_message_text()]).is_true()
		if is_failure():
			return
		assert_bool(await until(func() -> bool: return not tour().is_busy())).append_failure_message("%s: Show me did not end" % id).is_true()
	assert_bool(GuidedTour.is_done()).is_true()
	assert_bool(shell().settings().tour_finished().has(lesson)).append_failure_message("the lesson is not kept as finished").is_true()


## The card keeps its place rules while the window and the interface's style change under it.
func _check_sizes(id: String) -> void:
	for size: Vector2i in SIZES:
		get_window().size = size
		await frames(8)
		check_card("%s at %s" % [id, size])
	for preset: StringName in [&"sandbox", &"engineering"]:
		shell().apply_preset(preset)
		await frames(8)
		check_card("%s in %s" % [id, preset])


## Takes the project away and opens the scene in Czech, for the pass with *Show me*: its texts are the longest.
func start_over_in_czech() -> void:
	await start_over("cs")


func start_over(locale: String) -> void:
	tour().end()
	main.alignment_editor().leave()
	await frames(5)
	TranslationServer.set_locale(locale)
	Session.view().set_look(ViewState.ENGINEERING)
	Session.set_project_info({"project_id": "", "alignments": []})
	ProjectFiles.opened_run = {}
	ProjectFiles.made_new = ""
	GuidedTour.adopt_practice("")
	await reopen()
	shell().ribbon().look_chosen.emit(ViewState.ENGINEERING)  # the look is kept in the settings


## The card is inside the window, says the step's words, points at something shown and covers nothing of it.
func check_card(id: String) -> void:
	var card := tour().card()
	var window := Rect2(Vector2.ZERO, shell().size)
	assert_bool(card.is_visible_in_tree()).append_failure_message("%s: no card" % id).is_true()
	assert_bool(window.encloses(card.get_global_rect())).append_failure_message("%s: the card is at %s in %s" % [id, card.get_global_rect(), window]).is_true()
	if tour().card().shown_model()["note"] == "":
		assert_bool(tour().ring().pointed_at().has_area()).append_failure_message("%s: nothing is pointed at. Card: %s" % [id, card.shown_model()]).is_true()
	if tour().ring().get_window() == get_window():
		assert_bool(card.get_global_rect().intersects(tour().ring().pointed_at())) \
			.append_failure_message("%s: the card %s covers %s" % [id, card.get_global_rect(), tour().ring().pointed_at()]).is_false()

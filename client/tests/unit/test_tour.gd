extends GdUnitTestSuite
## The tutorial's engine (T-323): the lessons as data, the card's place, the rules of a step, and where the tutorial is found.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _SIZES: Array[Vector2] = [Vector2(1280, 680), Vector2(1280, 800), Vector2(1536, 864), Vector2(1920, 1080), Vector2(2560, 1440)]

var _shell: UiShell
var _tour: GuidedTour
var _state := {}


func after_test() -> void:
	if is_instance_valid(_tour):
		_tour.end()
	GuidedTour.adopt_practice("")
	TranslationServer.set_locale("en")
	Session._drop_project_caches()
	Session.set_project_info({})
	_shell = null
	await _settle()
	get_window().size = Vector2i(64, 64)


func _settle(count := 3) -> void:
	for _i in count:
		await get_tree().process_frame


## A shell and a tour on a registry of its own, whose two conditions and one target the test turns by hand.
func _open(size := Vector2i(1280, 800)) -> void:
	Session.set_project_info({})
	get_window().size = size
	var host := Control.new()
	host.size = Vector2(size)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await _settle()
	for path in _shell.settings().recent_files():
		_shell.settings().remove_recent(path)
	_state = {}
	var registry := TourRegistry.new(_shell.ribbon())
	for lesson in TourLessons.all():
		for step: Dictionary in lesson["steps"]:
			for target: String in step["targets"]:
				if not target.begins_with(TourRegistry.COMMAND) and not registry.has_target(target):
					registry.add_target(target, func() -> Variant: return _state.get("rect"), "How to bring [New] back.")
			for condition: String in [step.get("until", ""), step.get("requires", "")]:
				if not condition.is_empty() and not registry.has_condition(condition):
					registry.add_condition(condition, func(_base: Variant) -> bool: return _state.get(condition, false), Callable(), "First do that.")
	for kind: String in ["in_sample", "in_practice", "making_practice"]:
		if not registry.has_condition(kind):
			registry.add_condition(kind, func(_base: Variant) -> bool: return _state.get(kind, false))
	registry.add_action("open_sample", func() -> void: _state["asked"] = "sample", false)
	registry.add_action("open_practice", func() -> void: _state["asked"] = "practice", false)
	_tour = GuidedTour.new()
	add_child(_tour)
	auto_free(_tour)
	_tour.setup(_shell, registry)
	await _settle()


func _model() -> Dictionary:
	return _tour.card().shown_model()


# --- the lessons as data -------------------------------------------------------------------------------------

func test_every_lesson_is_whole() -> void:
	assert_int(TourLessons.all().size()).is_equal(TourLessons.ORDER.size())
	for lesson in TourLessons.all():
		assert_array(["sample", "practice", ""]).append_failure_message(str(lesson["id"])).contains([lesson["works_in"]])
		assert_int(int(lesson["minutes"])).is_between(2, 5)
		assert_int((lesson["steps"] as Array).size()).is_between(3, 10)
		var seen := {}
		for step: Dictionary in lesson["steps"]:
			assert_bool(seen.has(step["id"])).is_false()
			seen[step["id"]] = true
			assert_array(step["targets"]).append_failure_message("%s points at nothing" % step["id"]).is_not_empty()
			var said := String(step["text"])
			# at most three sentences: one ends with a point or a colon-free mark before a space and a capital, or at the end
			var sentences := RegEx.create_from_string("[.!?](\\s|$)").search_all(said).size()
			assert_int(sentences).append_failure_message("%s: %s" % [step["id"], said]).is_between(1, 3)


## A control is named in a text by its own key, so a renamed control or a mistyped name is found here, in both languages.
func test_every_control_named_in_a_text_is_a_key_of_the_catalogue() -> void:
	var czech := TranslationServer.get_translation_object("cs")
	for lesson in TourLessons.all():
		var texts: Array = [lesson["summary"], lesson["end"]]
		for step: Dictionary in lesson["steps"]:
			texts.append(step["text"])
			texts.append(step["title"])
		for text: String in texts:
			var names := TourLessons.names_in(text)
			for found in names:
				var context := StringName(found.get_slice("|", 1)) if found.contains("|") else &""
				assert_str(String(czech.get_message(found.get_slice("|", 0), context))) \
					.append_failure_message("“%s” in “%s” is no control's text" % [found, text]).is_not_empty()
			var there := TourLessons.names_in(String(czech.get_message(text)))
			names.sort()
			there.sort()
			assert_array(Array(there)).append_failure_message("the Czech text names other controls: %s" % text).is_equal(Array(names))


# --- the card's place ----------------------------------------------------------------------------------------

func test_the_card_never_covers_its_target_and_stays_inside() -> void:
	for window in _SIZES:
		for card: Vector2 in [Vector2(304, 210), Vector2(304, 290)]:
			for size: Vector2 in [Vector2(60, 28), Vector2(300, 60), Vector2(620, 400), Vector2(window.x - 40.0, 60)]:
				for at: Vector2 in [Vector2.ZERO, Vector2(0.5, 0.0), Vector2(1.0, 0.0), Vector2(0.5, 0.5), Vector2(0.0, 1.0), Vector2.ONE]:
					var target := Rect2((window - size) * at, size)
					var spot := Rect2(TourPlacement.place(window, target, card), card)
					var told := "card %s, target %s in %s" % [spot, target, window]
					assert_bool(spot.intersects(target)).append_failure_message(told).is_false()
					assert_bool(Rect2(Vector2.ZERO, window).encloses(spot)).append_failure_message(told).is_true()


func test_the_card_keeps_clear_of_a_dialog_and_a_dialog_makes_room() -> void:
	var card := Vector2(304, 240)
	for window in _SIZES:
		var size := Vector2(640, 420)
		var x := (window.x - size.x) * 0.5
		x += TourPlacement.shift_of_dialog(window.x, x, size.x, card.x)
		var dialog := Rect2(Vector2(x, 100), size)
		var blocked: Array[Rect2] = [dialog]
		var at := TourPlacement.place(window, Rect2(), card, blocked)
		assert_bool(TourPlacement.is_clear(at, card, Rect2(), blocked)).append_failure_message("%s, %s in %s" % [at, dialog, window]).is_true()
		assert_bool(Rect2(Vector2.ZERO, window).encloses(dialog)).is_true()


## What gives way is spared while there is a place beside it, and is covered rather than a dialog.
func test_the_card_covers_what_gives_way_before_a_dialog() -> void:
	var card := Vector2(304, 240)
	var window := Vector2(1280, 800)
	var target := Rect2(700, 300, 60, 40)
	var usual := Rect2(TourPlacement.place(window, target, card), card)
	var map: Array[Rect2] = [usual.grow(-20.0)]
	var beside := TourPlacement.place(window, target, card, [], map)
	assert_bool(TourPlacement.is_clear(beside, card, target, map)).is_true()
	var left: Array[Rect2] = [Rect2(0, 0, 900, 800)]
	var right: Array[Rect2] = [Rect2(910, 0, 370, 800)]
	assert_bool(TourPlacement.is_clear(TourPlacement.place(window, Rect2(), card, left, right), card, Rect2(), left)).is_true()


## Every text of every lesson in both languages fits the card, and the card the smallest window beside a target in the middle.
## While the view moves, the target and what is kept clear move with it. A card that went along would leave a click beside its button.
func test_the_card_stands_still_while_the_view_moves_and_under_the_pointer() -> void:
	await _open()
	_state = {"in_sample": true, "rect": Rect2(200, 300, 40, 40)}
	_tour.start("look_around")
	await _settle()
	var stood := _tour.card().position
	for step in 10:
		_state["rect"] = Rect2(700 + 10 * step, 300, 40, 40)
		await _settle(1)
		assert_vector(_tour.card().position).is_equal(stood)
	var motion := InputEventMouseMotion.new()
	motion.position = _tour.card().get_global_rect().get_center()
	motion.global_position = motion.position
	get_viewport().push_input(motion)
	await get_tree().create_timer(0.6).timeout
	assert_vector(_tour.card().position).append_failure_message("the card left the pointer").is_equal(stood)
	motion = motion.duplicate()
	motion.position = Vector2(1270, 790)
	motion.global_position = motion.position
	get_viewport().push_input(motion)
	await get_tree().create_timer(0.6).timeout
	assert_vector(_tour.card().position).append_failure_message("the card did not go to its target").is_not_equal(stood)
	# What would cover the target moves at once.
	_state["rect"] = Rect2(_tour.card().get_global_rect().get_center(), Vector2(40, 40))
	await _settle(2)
	assert_bool(_tour.card().get_global_rect().intersects(_state["rect"])).is_false()


func test_no_text_is_cut_off_in_either_language() -> void:
	for locale: String in ["en", "cs"]:
		TranslationServer.set_locale(locale)
		await _open(Vector2i(1280, 680))
		_state = {"rect": Rect2(500, 200, 280, 200), "in_sample": true, "in_practice": true}
		for lesson in TourLessons.all():
			_tour.start(lesson["id"])
			for index in (lesson["steps"] as Array).size():
				var step: Dictionary = lesson["steps"][index]
				_state[step.get("requires", "")] = true
				await _settle(2)
				var card := _tour.card()
				var told := "%s %s/%s at %s: %s" % [locale, lesson["id"], step["id"], card.get_global_rect(), _model()["text"]]
				assert_bool(Rect2(0, 0, 1280, 680).encloses(card.get_global_rect())).append_failure_message(told).is_true()
				assert_float(card.size.y).append_failure_message(told).is_less(420.0)
				for label: Label in card.find_children("*", "Label", true, false):
					if label.visible:
						assert_int(label.get_visible_line_count()).append_failure_message("%s | %s" % [label.text, told]).is_equal(label.get_line_count())
				for button: Button in card.find_children("*", "Button", true, false):
					assert_bool(card.get_global_rect().encloses(button.get_global_rect())).append_failure_message("%s | %s" % [button.text, told]).is_true()
				_tour._enter(index + 1)
		_tour.end()


# --- a step --------------------------------------------------------------------------------------------------

func test_a_step_ends_when_its_condition_comes_true_and_not_when_it_holds_already() -> void:
	await _open()
	_state = {"rect": Rect2(400, 300, 100, 40), "in_sample": true}
	_tour.start("look_around")
	await _settle(5)
	assert_int(GuidedTour.step_index()).append_failure_message("a step done before stays, so Back does not bounce").is_equal(0)
	assert_str(_model()["note"]).is_equal("You have done this already.")
	assert_object(_tour.card().button(TourCard.NEXT)).is_not_null()
	Session.set_project_info({"project_id": "p1", "alignments": []})
	_tour.next()
	await _settle(30)
	assert_int(GuidedTour.step_index()).append_failure_message("no step ends by a timer").is_equal(1)
	assert_object(_tour.card().button(TourCard.SKIP)).is_not_null()
	_state["view.turned"] = true
	await _settle()
	assert_int(GuidedTour.step_index()).is_equal(2)
	_tour.back()
	await _settle()
	assert_int(GuidedTour.step_index()).append_failure_message("Back stays on the step gone back to").is_equal(1)


func test_another_project_stops_the_lesson_until_the_user_decides() -> void:
	await _open()
	_state = {"rect": Rect2(400, 300, 100, 40)}
	_tour.start("look_around")
	Session.set_project_info({"project_id": "p1", "alignments": []})
	await _settle()
	_state["in_sample"] = true
	await _settle()
	assert_int(GuidedTour.step_index()).is_equal(1)
	_state["in_sample"] = false
	Session.set_project_info({"project_id": "users_own", "alignments": []})
	_state["view.turned"] = true
	await _settle()
	assert_int(GuidedTour.step_index()).append_failure_message("the lesson went on in the user's own project").is_equal(1)
	assert_object(_tour.card().button(TourCard.SHOW_ME)).is_null()
	assert_bool(_state.has("asked")).is_false()
	_tour.card().button(TourCard.PREPARE).pressed.emit()
	await _settle()
	assert_str(_state["asked"]).is_equal("sample")


func test_skipping_the_step_that_opens_the_project_does_not_take_the_users_own() -> void:
	await _open()
	Session.set_project_info({"project_id": "users_own", "alignments": []})
	_tour.start("own_line")
	_tour.next()
	_tour.next()
	await _settle()
	assert_int(GuidedTour.step_index()).is_equal(2)
	assert_bool(_tour.is_at_home()).is_false()
	assert_bool(GuidedTour.is_practice("users_own")).is_false()
	assert_object(_tour.card().button(TourCard.PREPARE)).is_not_null()


func test_a_step_that_cannot_be_done_says_why() -> void:
	await _open()
	_state = {"rect": Rect2(400, 300, 100, 40)}
	_tour.start("own_line")
	Session.set_project_info({"project_id": "p1", "alignments": []})
	_state["project.fresh"] = true
	_tour._enter(1)
	_tour.next()
	_tour.next()
	await _settle()
	assert_str(TourLessons.steps("own_line")[GuidedTour.step_index()]["requires"]).is_equal("design.made")
	assert_str(_model()["note"]).is_equal("First do that.")
	assert_bool(_model()["warns"]).is_true()
	var step: Dictionary = TourLessons.steps("own_line")[GuidedTour.step_index()]
	assert_object(_tour.card().button(TourCard.SHOW_ME)).append_failure_message("offered though the app cannot do it").is_null()
	_tour.registry().add_action(step["show_me"], func() -> void: pass)
	await _settle()
	assert_bool(_tour.card().button(TourCard.SHOW_ME).disabled).is_true()


func test_a_hidden_target_says_how_to_bring_it_back_and_the_card_follows_the_window() -> void:
	await _open()
	_state = {}
	_tour.start("look_around")
	await _settle()
	assert_str(_model()["note"]).is_equal("How to bring “New” back.")
	assert_bool(_tour.ring().pointed_at().has_area()).is_false()
	_state["rect"] = Rect2(900, 500, 200, 100)
	await _settle()
	assert_str(_model()["note"]).is_empty()
	assert_bool(_tour.ring().pointed_at() == Rect2(900, 500, 200, 100)).is_true()
	var before := _tour.card().position
	_state["rect"] = Rect2(300, 100, 200, 100)
	await get_tree().create_timer(0.6).timeout  # the card waits until the target rests
	assert_bool(_tour.card().position == before).is_false()


func test_the_card_gives_no_reason_while_the_app_is_at_work() -> void:
	await _open()
	_state = {}
	_tour.start("look_around")
	await _settle()
	assert_str(_model()["note"]).is_equal("How to bring “New” back.")
	_tour._busy = true
	await _settle()
	assert_str(_model()["note"]).is_empty()


func test_the_practice_project_is_the_tutorials_only_while_it_is_open() -> void:
	await _open()
	Session.set_project_info({"project_id": "practice", "alignments": []})
	GuidedTour.adopt_practice("practice")
	Session.set_project_info({"project_id": "practice", "alignments": []})
	assert_bool(GuidedTour.is_practice("practice")).is_true()
	Session.set_project_info({"project_id": "users_own", "alignments": []})
	assert_bool(GuidedTour.is_practice("practice")).is_false()


## Back from the end card, then the window closes: the look is the user's again, and it still is when they stay and leave the lesson.
func test_closing_the_window_puts_the_users_look_back_in_every_state() -> void:
	await _open()
	var look := {"now": "own"}
	_tour.registry().add_setting("look", func() -> String: return look["now"], func(value: String) -> void: look["now"] = value)
	_tour.start("look_around")
	for _step in TourLessons.steps("look_around").size():
		_tour.next()
	look["now"] = "lesson"
	_tour.back()
	assert_bool(GuidedTour.is_done()).is_false()
	_tour.notification(NOTIFICATION_WM_CLOSE_REQUEST)
	assert_str(look["now"]).is_equal("own")
	look["now"] = "lesson"
	_tour.end()
	assert_str(look["now"]).is_equal("own")


func test_escape_hides_the_card_and_the_small_button_brings_it_back() -> void:
	await _open()
	_state = {"rect": Rect2(400, 300, 100, 40)}
	_tour.start("look_around")
	await _settle()
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.pressed = true
	get_viewport().push_input(escape)
	await _settle()
	assert_bool(_tour.card().visible).is_false()
	assert_bool(_tour.pill().is_visible_in_tree()).is_true()
	assert_str(_tour.pill().text).is_equal("Tutorial: step 1 of 8")
	assert_bool(GuidedTour.is_running()).append_failure_message("hidden is not ended").is_true()
	_tour.pill().pressed.emit()
	await _settle()
	assert_bool(_tour.card().visible).is_true()
	assert_bool(_tour.pill().visible).is_false()


## A control on a tab that is not open is shown through its tab, with a sentence that names it.
func test_a_command_on_another_tab_points_at_the_tab() -> void:
	await _open()
	var ribbon := _shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_MODEL)
	var found: Dictionary = _tour.registry().find(["command:corridor.build"], get_window())
	assert_object(found["control"]).is_same(ribbon.tab_button(Ribbon.TAB_CONSTRUCT))
	assert_str(found["note"]).is_equal("Open the tab “Track and junctions” first.")
	ribbon.set_active_tab(Ribbon.TAB_CONSTRUCT)
	assert_object(_tour.registry().find(["command:corridor.build"], get_window())["control"]).is_same(ribbon.button(Ribbon.CMD_BUILD_CORRIDOR))


# --- where the tutorial is found -----------------------------------------------------------------------------

func test_the_start_card_offers_the_tutorial_first_to_a_newcomer_and_once() -> void:
	await _open()
	var page := _shell.start_page()
	page.set_project_known()
	await _settle(3)
	assert_str(page.buttons()[0].text).is_equal("Tutorial")
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("the first button has the keys").is_same(page.tutorial_button())
	assert_bool(GuidedTour.is_running()).append_failure_message("it never opens by itself").is_false()
	assert_str((page.find_child("Hint", true, false) as Label).text).starts_with("New here?")
	Session.set_project_info({"project_id": "p1", "alignments": []})
	page.refresh()
	assert_bool(_shell.settings().tour_offered()).is_true()
	Session.set_project_info({})
	page.refresh()
	assert_str((page.find_child("Hint", true, false) as Label).text).starts_with("No project is open.")


func test_a_user_with_a_recent_project_starts_at_new_project() -> void:
	await _open()
	var page := _shell.start_page()
	_shell.settings().push_recent("/projects/line.coypub")
	page.set_project_known()
	await _settle(3)
	assert_object(page.buttons()[0]).is_same(page.new_button())
	assert_bool(page.buttons().has(page.tutorial_button())).is_true()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("Enter starts a new project").is_same(page.new_button())


func test_the_help_menu_ticks_the_finished_lessons_and_forgets_them() -> void:
	await _open()
	var menu := _shell.ribbon().help_menu()
	menu.fill()
	var popup := menu.get_popup()
	assert_str(popup.get_item_text(1)).is_equal("1. Look around · 3 min")
	assert_bool(popup.is_item_checked(1)).is_false()
	assert_str(popup.get_item_text(popup.item_count - 1)).is_equal("Manual (F1)")
	assert_str(popup.get_item_text(popup.item_count - 2)).is_equal("Connect a headset…")
	var asked: Array[StringName] = []
	_shell.ribbon().command_invoked.connect(func(id: StringName) -> void: asked.append(id))
	popup.index_pressed.emit(popup.item_count - 2)
	assert_array(asked).is_equal([&"vr.connect"] as Array[StringName])
	_state = {"rect": Rect2(400, 300, 100, 40)}
	_tour.start("look_around")
	Session.set_project_info({"project_id": "p1", "alignments": []})
	_state["in_sample"] = true
	for _step in TourLessons.steps("look_around").size():
		_tour.next()
	assert_bool(GuidedTour.is_done()).is_true()
	menu.fill()
	assert_bool(popup.is_item_checked(1)).is_true()
	_tour.start("own_line")
	_tour.next()
	_tour.forget_finished()
	assert_array(Array(_shell.settings().tour_finished())).is_empty()
	assert_str(GuidedTour.lesson_id()).append_failure_message("the lesson in progress goes on").is_equal("own_line")
	assert_int(GuidedTour.step_index()).is_equal(1)
	_tour.end()
	_tour.forget_finished()
	assert_bool(GuidedTour.is_running()).append_failure_message("forgetting starts nothing").is_false()


func test_the_progress_is_kept_in_the_users_settings() -> void:
	var path := "user://t323_settings.cfg"
	var settings := UserSettings.new(path)
	settings.set_tour_finished(PackedStringArray(["look_around", "own_line"]))
	settings.set_tour_offered(true)
	settings.save()
	var read := UserSettings.new(path)
	assert_array(Array(read.tour_finished())).is_equal(["look_around", "own_line"])
	assert_bool(read.tour_offered()).is_true()
	DirAccess.remove_absolute(path)


func test_show_me_presses_no_button_the_user_could_not_press() -> void:
	await _open()
	var registry := _tour.registry()
	var button := Button.new()
	button.tooltip_text = "What it does\nWhy it cannot be pressed"
	button.disabled = true
	var presses: Array[int] = []
	button.pressed.connect(func() -> void: presses.append(1))
	add_child(button)
	auto_free(button)
	registry.add_action("press_it", func() -> void: registry.press(button), false)
	assert_bool(registry.press(button)).is_false()
	assert_array(presses).is_empty()
	assert_str(registry.refusal).is_equal("Why it cannot be pressed")
	_state = {"rect": Rect2(400, 300, 100, 40)}
	_tour.start("look_around")
	registry.press(button)
	await _settle()
	assert_str(_model()["note"]).append_failure_message("the card does not say why").is_equal("Why it cannot be pressed")
	_tour.next()
	assert_str(registry.refusal).append_failure_message("the reason stays into the next step").is_empty()
	button.disabled = false
	assert_bool(registry.press(button)).is_true()
	assert_int(presses.size()).is_equal(1)


func test_no_action_runs_in_a_project_that_is_not_the_tours() -> void:
	await _open()
	var ran: Array[String] = []
	_tour.registry().add_action("write", func() -> void: ran.append("write"))
	Session.set_project_info({"project_id": "users_own", "alignments": []})
	await _tour.registry().run("write")
	_tour.start("section_and_volumes")
	await _tour.registry().run("write")
	assert_array(ran).is_empty()
	GuidedTour.set_making({"project": "users_own"})
	await _tour.registry().run("write")
	assert_array(ran).append_failure_message("the project the tour is making is its own").has_size(1)
	_tour.end()
	assert_dict(GuidedTour.making()).is_empty()
	await _tour.registry().run("write")
	assert_array(ran).has_size(1)


func test_what_a_lesson_changed_goes_back_as_the_user_leaves_it() -> void:
	await _open()
	var look := {"now": "plain"}
	_tour.registry().add_setting("look", func() -> String: return look["now"], func(value: String) -> void: look["now"] = value)
	_tour.start("look_around")
	look["now"] = "fine"
	_tour.start("own_line")
	assert_str(look["now"]).is_equal("plain")
	look["now"] = "fine"
	_tour.end()
	assert_str(look["now"]).is_equal("plain")


func test_an_ordinary_start_forgets_the_step_kept_for_vr() -> void:
	await _open()
	_shell.settings().set_tour_resume("virtual_reality:3")
	_tour.forget_restart()
	assert_str(_shell.settings().tour_resume()).is_empty()

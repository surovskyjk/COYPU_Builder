extends GdUnitTestSuite
## The map and its card (T-328): pixels and places, north up and turned, the edge marker, the scale, dragging and clicking, how seldom the ground is
## drawn, the choices kept in the settings, and the card's forms in the shell.

const NEAR := 0.01
const SIZE := Vector2(300.0, 200.0)
const SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _model: NavModel
var _map: NavMap
var _place := NavPlace.new()


var _window := Vector2i.ZERO


func before_test() -> void:
	_window = get_window().size
	_place = NavPlace.new()
	_model = auto_free(NavModel.new())
	var table := PlanFixture.table("a")
	_model.setup(func() -> Array: return [{"id": "a", "name": "Line", "road": false, "table": table}], Callable(), Callable())
	_model.refresh(10000)
	_map = auto_free(NavMap.new())
	add_child(_map)
	_map.setup(_model, null)
	_map.size = SIZE
	_map.set_width_m(1000.0)


func after_test() -> void:
	get_window().size = _window


func _stand(x: float, z: float, yaw := 0.0) -> void:
	_place.eye = PackedFloat64Array([x, 0.0, z])
	_place.about = _place.eye
	_place.yaw = yaw
	_map.show_place(_place)


func test_the_width_is_that_of_the_shorter_side_and_north_is_up() -> void:
	_stand(500.0, -300.0)
	assert_float(_map.metres_per_px()).is_equal_approx(5.0, 1e-6)
	assert_vector(_map.px_of(Vector2(500.0, -300.0))).is_equal_approx(SIZE * 0.5, Vector2.ONE * NEAR)
	assert_vector(_map.px_of(Vector2(550.0, -400.0))).is_equal_approx(Vector2(160.0, 80.0), Vector2.ONE * NEAR)


## Turned with the view, what lies ahead is up; and a pixel's place gives the pixel back.
func test_the_map_turns_with_the_view() -> void:
	_map.turning = true
	_stand(500.0, 0.0, deg_to_rad(90.0))  # looks west
	assert_vector(_map.px_of(Vector2(400.0, 0.0))).is_equal_approx(Vector2(150.0, 80.0), Vector2.ONE * NEAR)
	for px: Vector2 in [Vector2(10.0, 10.0), Vector2(222.0, 131.0)]:
		assert_vector(_map.px_of(_map.plan_of(px))).is_equal_approx(px, Vector2.ONE * NEAR)


func test_the_direction_of_view() -> void:
	assert_vector(NavPlace.direction_of(NavPlace.yaw_of(Basis.IDENTITY))).is_equal_approx(Vector2(0.0, -1.0), Vector2.ONE * 1e-4)
	assert_vector(NavPlace.direction_of(NavPlace.yaw_of(Basis(Vector3.UP, -PI * 0.5)))).is_equal_approx(Vector2(1.0, 0.0), Vector2.ONE * 1e-4)
	# Straight down, as in the plan: where the top of the picture points.
	var down := Basis.looking_at(Vector3.DOWN, Vector3.RIGHT)
	assert_vector(NavPlace.direction_of(NavPlace.yaw_of(down))).is_equal_approx(Vector2(1.0, 0.0), Vector2.ONE * 1e-4)


## The desktop's eye can lie outside the map around the view's centre: its marker stands at the edge towards it.
func test_an_eye_outside_the_map_is_marked_at_its_edge() -> void:
	_place.about = PackedFloat64Array([0.0, 0.0, 0.0])
	_place.eye = PackedFloat64Array([9000.0, 0.0, 0.0])
	_map.show_place(_place)
	assert_vector(_map.user_px()).is_equal_approx(Vector2(288.0, 100.0), Vector2.ONE * NEAR)


func test_the_scale_is_a_round_length_that_fits() -> void:
	for case: Array in [[1000.0, 200.0, "200 m"], [100.0, 20.0, "20 m"], [30000.0, 10000.0, "10 km"]]:
		_map.set_width_m(case[0])
		assert_float(_map.scale_bar()["metres"]).is_equal_approx(case[1], 1e-6)
		assert_float(float(_map.scale_bar()["metres"]) / _map.metres_per_px()).is_between(30.0, 80.01)
		assert_str(_map.scale_bar()["text"]).is_equal(case[2])


func _press(at: Vector2, button: MouseButton, down: bool) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = button
	event.pressed = down
	event.position = at
	_map._gui_input(event)


func _move(at: Vector2) -> void:
	var event := InputEventMouseMotion.new()
	event.position = at
	_map._gui_input(event)


func test_a_click_chooses_the_place_and_a_drag_does_not() -> void:
	_stand(500.0, 0.0)
	var chosen := []
	var follows := []
	_map.place_chosen.connect(func(at: Vector2, reach_m: float) -> void: chosen.append([at, reach_m]))
	_map.follow_changed.connect(func(on: bool) -> void: follows.append(on))
	_press(Vector2(160.0, 100.0), MOUSE_BUTTON_LEFT, true)
	_move(Vector2(162.0, 100.0))
	_press(Vector2(162.0, 100.0), MOUSE_BUTTON_LEFT, false)
	assert_int(chosen.size()).is_equal(1)
	assert_vector(chosen[0][0]).is_equal_approx(Vector2(560.0, 0.0), Vector2.ONE * NEAR)
	assert_float(chosen[0][1]).is_equal_approx(60.0, NEAR)
	assert_bool(_map.follows()).is_true()
	_press(Vector2(160.0, 100.0), MOUSE_BUTTON_LEFT, true)
	_move(Vector2(100.0, 100.0))
	_press(Vector2(100.0, 100.0), MOUSE_BUTTON_LEFT, false)
	assert_int(chosen.size()).is_equal(1)
	assert_bool(_map.follows()).is_false()
	assert_vector(_map.plan_of(SIZE * 0.5)).is_equal_approx(Vector2(800.0, 0.0), Vector2.ONE * NEAR)
	_map.follow()
	assert_vector(_map.plan_of(SIZE * 0.5)).is_equal_approx(Vector2(500.0, 0.0), Vector2.ONE * NEAR)
	assert_array(follows).is_equal([false, true])


func test_the_zoom_keeps_the_place_under_the_pointer_after_a_drag_and_has_ends() -> void:
	_stand(500.0, 0.0)
	_press(Vector2(160.0, 100.0), MOUSE_BUTTON_LEFT, true)
	_move(Vector2(100.0, 100.0))
	_press(Vector2(100.0, 100.0), MOUSE_BUTTON_LEFT, false)
	var under := _map.plan_of(Vector2(40.0, 60.0))
	_press(Vector2(40.0, 60.0), MOUSE_BUTTON_WHEEL_UP, true)
	assert_float(_map.width_m()).is_less(1000.0)
	assert_vector(_map.plan_of(Vector2(40.0, 60.0))).is_equal_approx(under, Vector2.ONE * NEAR)
	_map.zoom(100.0)
	assert_float(_map.width_m()).is_equal(NavMap.WIDTH_MIN_M)
	_map.zoom(-100.0)
	assert_float(_map.width_m()).is_equal(NavMap.WIDTH_MAX_M)


## Riding along, the ground is only moved: it is drawn again after the map has gone far.
func test_the_ground_is_drawn_seldom() -> void:
	_stand(500.0, 0.0)
	await get_tree().process_frame
	await get_tree().process_frame
	var drawn := _map.ground_draws()
	for step in 10:
		_stand(500.0 + step * 10.0, 0.0, step * 0.1)
		await get_tree().process_frame
	assert_int(_map.ground_draws()).is_equal(drawn)
	_stand(3000.0, 0.0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(_map.ground_draws()).is_equal(drawn + 1)


func test_the_choices_are_kept() -> void:
	var path := "user://t328_settings_%d.cfg" % Time.get_ticks_usec()
	var settings := UserSettings.new()
	settings._path = path
	settings.set_navigation(&"turning", true)
	settings.set_navigation(&"width_m", 820.0)
	settings.set_navigation(&"figures", "speed,cant")
	settings.set_navigation(&"whose", 2)
	settings.set_navigation(&"pin", NavigationCard.Pin.LEFT)
	settings.set_navigation(&"shown", "no")  # not of its type
	settings.set_navigation(&"nothing", 1)
	var again := UserSettings.new()
	again._path = path
	again._load()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	assert_bool(again.navigation(&"turning")).is_true()
	assert_bool(again.navigation(&"shown")).is_true()
	assert_float(again.navigation(&"width_m")).is_equal(820.0)
	assert_int(again.navigation(&"whose")).is_equal(2)
	assert_str(again.navigation(&"figures")).is_equal("speed,cant")
	assert_int(again.navigation(&"pin")).is_equal(NavigationCard.Pin.LEFT)
	again._load_navigation(&"pin", "7")
	assert_int(again.navigation(&"pin")).is_equal(NavigationCard.Pin.LEFT)
	assert_int(NavigationCard.Pin.size()).is_equal(UserSettings.NAVIGATION_PINS)


func _navigation(settings: UserSettings) -> Navigation:
	var table := PlanFixture.table("a")
	var navigation: Navigation = auto_free(Navigation.new())
	add_child(navigation)
	navigation.setup(settings, null, {"lines": func() -> Array: return [{"id": "a", "name": "Line", "road": false, "table": table}],
		"structures": func() -> Array: return [], "playback": func() -> PlaybackController: return null,
		"view": func() -> NavPlace: return _place})
	navigation.model.refresh()
	return navigation


func test_a_figure_is_chosen_and_left_out_and_none_stays_none() -> void:
	var navigation := _navigation(UserSettings.new())
	assert_array(navigation.chosen()).is_equal(FigureText.DEFAULT)
	navigation.set_chosen(FigureText.HEIGHT, true)
	assert_bool(navigation.chosen().has(FigureText.HEIGHT)).is_true()
	for id in FigureText.ALL:
		navigation.set_chosen(id, false)
	assert_array(navigation.chosen()).is_empty()


## Both styles and three windows: the card lies in the free part of the view, in one of its forms, and a hidden map leaves its button.
func test_the_card_in_the_shell() -> void:
	for size: Vector2i in [Vector2i(1280, 720), Vector2i(1280, 800), Vector2i(1920, 1080)]:
		for preset: StringName in [&"engineering", &"sandbox"]:
			var what := "%s %s" % [size, preset]
			get_window().size = size
			var host := Control.new()
			host.size = Vector2(size)
			add_child(host)
			var shell := (load(SHELL_SCENE) as PackedScene).instantiate() as UiShell
			host.add_child(shell)
			await get_tree().process_frame
			await get_tree().process_frame
			shell.apply_preset(preset, 1.0)
			var above := [0.0]
			var framing := shell.framing_offset_px()
			var navigation := _navigation(UserSettings.new())
			navigation.set_pin(NavigationCard.Pin.HERE)
			var card := NavigationCard.new()
			card.setup(navigation, shell, func() -> float: return above[0])
			shell.set_corner_card(card)
			for room_above: float in [0.0, 110.0 - shell.view_bar_px()]:  # the plan view's own furniture is beside the cameras
				above[0] = room_above
				shell.place_corner_card()
				await get_tree().process_frame
				await get_tree().process_frame
				assert_bool(card.is_open()).append_failure_message("%s is closed" % what).is_true()
				var free := shell.free_view_rect()
				var free_window := Rect2(shell.view_rect().position + free.position, free.size)
				assert_bool(free_window.encloses(card.get_global_rect())).append_failure_message("%s: %s in %s" % [what, card.get_global_rect(), free_window]).is_true()
				var wanted := (card.map().get_parent() as Control).custom_minimum_size
				assert_float(card.map().size.x).append_failure_message("%s, %s above" % [what, room_above]).is_equal_approx(wanted.x, 1.5)
			assert_vector(shell.framing_offset_px()).is_equal(framing)
			assert_bool(shell.view_exclusions().size() > shell.view_exclusions(false).size()).is_true()
			navigation.set_shown(false)
			await get_tree().process_frame
			assert_bool(card.is_open()).is_false()
			assert_bool(card.visible).is_true()
			shell.set_chrome_visible(false)
			assert_bool(card.visible).is_false()
			shell.close_dialogs()
			host.queue_free()
			await get_tree().process_frame


## Which cant the deficiency is with, and that the run is stale, can be read in every language, style and form of the card.
func test_the_marks_fit_the_card() -> void:
	var before := TranslationServer.get_locale()
	get_window().size = Vector2i(1280, 800)
	for locale: String in ["en", "cs", "de"]:
		TranslationServer.set_locale(locale)
		for preset: StringName in [&"engineering", &"sandbox"]:
			var shell := (load(SHELL_SCENE) as PackedScene).instantiate() as UiShell
			add_child(shell)
			await get_tree().process_frame
			await get_tree().process_frame
			shell.apply_preset(preset, 1.0)
			var above := [0.0]
			var card := NavigationCard.new()
			var navigation := _navigation(UserSettings.new())
			navigation.set_pin(NavigationCard.Pin.HERE)
			card.setup(navigation, shell, func() -> float: return above[0])
			shell.set_corner_card(card)
			card.set_process(false)
			for room_above: float in [0.0, 110.0]:
				above[0] = room_above
				shell.place_corner_card()
				for state: String in ["design", "excess", "without"]:
					var figures := FigureMarks.marked(state)
					card.figures_view().show_figures(figures)
					card._say(card._title, FigureText.title(figures), "")
					await get_tree().process_frame
					await get_tree().process_frame
					assert_bool(card.is_open()).is_true()
					assert_bool(card.get_global_rect().encloses(card.figures_view().get_global_rect())).append_failure_message("%s in %s" % [card.figures_view().get_global_rect(), card.get_global_rect()]).is_true()
					assert_str(card.figures_view().caption_text(FigureText.DEFICIENCY)).is_equal(FigureText.caption(FigureText.DEFICIENCY, figures))
					for label: Label in [card._title, card.figures_view()._captions[FigureText.CANT], card.figures_view()._values[FigureText.CANT], card.figures_view()._captions[FigureText.DEFICIENCY]]:
						assert_bool(FigureMarks.fits(label)).append_failure_message("%s %s %s: '%s' in %s" % [locale, preset, room_above, label.text, label.size.x]).is_true()
			shell.close_dialogs()
			shell.queue_free()
			await get_tree().process_frame
	TranslationServer.set_locale(before)


class Credited extends MapImagery:
	var asked := 0

	func tiles_about(_centre: Vector2, _half_m: float, _metres_per_px: float) -> Array[Vector3i]:
		return []

	func attribution(_keys: Array[Vector3i]) -> String:
		asked += 1
		return "Survey"


## Between two readings of the figures a frame writes nothing: neither the figures nor whose imagery it is are put into words again.
func test_the_card_writes_only_what_changed() -> void:
	get_window().size = Vector2i(1280, 800)
	var shell := (load(SHELL_SCENE) as PackedScene).instantiate() as UiShell
	add_child(shell)
	await get_tree().process_frame
	var navigation := _navigation(UserSettings.new())
	navigation.set_pin(NavigationCard.Pin.HERE)
	var card := NavigationCard.new()
	card.setup(navigation, shell, func() -> float: return 0.0)
	shell.set_corner_card(card)
	shell.place_corner_card()
	var credited: Credited = auto_free(Credited.new())
	card.map()._imagery = credited
	card.map()._redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	card.set_process(false)
	card._process(0.016)
	var source := card._source
	assert_str(source.text).is_equal("Survey")
	assert_bool(source.visible).is_true()
	var radius := card.figures_view()._values[FigureText.RADIUS] as Label
	var written := radius.text
	assert_str(written).is_not_equal(FigureText.DASH)
	var asked := credited.asked
	navigation.figures._made = Time.get_ticks_msec() + 100000  # the figures are not read again
	radius.text = "kept"
	for _frame in 5:
		card._process(0.016)
	assert_str(radius.text).is_equal("kept")
	assert_int(credited.asked).is_equal(asked)
	navigation.figures._made = -LiveFigures.REFRESH_MS
	card._process(0.016)
	assert_str(radius.text).is_equal(written)
	# A choice builds the labels anew, and they are filled at once.
	navigation.figures._made = Time.get_ticks_msec() + 100000
	navigation.set_chosen(FigureText.HEIGHT, true)
	card._process(0.016)
	assert_str(card.figures_view().value_text(FigureText.RADIUS)).is_equal(written)
	shell.close_dialogs()
	shell.queue_free()
	await get_tree().process_frame


## In a view too low for the card its button opens the choice of the figures, and with fewer of them the card comes.
func test_a_view_without_room_offers_fewer_figures() -> void:
	get_window().size = Vector2i(1280, 720)
	var shell := (load(SHELL_SCENE) as PackedScene).instantiate() as UiShell
	add_child(shell)
	await get_tree().process_frame
	var navigation := _navigation(UserSettings.new())
	navigation.set_pin(NavigationCard.Pin.HERE)
	for id in FigureText.ALL:
		navigation.set_chosen(id, true)
	var card := NavigationCard.new()
	card.setup(navigation, shell, func() -> float: return shell.free_view_rect().size.y - 215.0)
	shell.set_corner_card(card)
	shell.place_corner_card()
	assert_bool(card.is_open()).is_false()
	assert_bool(card.lacks_room()).is_true()
	var open := card.find_child("Open", true, false) as MapButton
	assert_str(open.tooltip_text).is_equal(NavigationCard.no_room_text())
	open.pressed.emit()
	assert_bool(card.menu().visible).is_true()
	assert_bool(navigation.is_shown()).is_true()
	for id in FigureText.ALL:
		navigation.set_chosen(id, id == FigureText.CHAINAGE)
	card.menu().hide()
	await get_tree().process_frame
	assert_bool(card.lacks_room()).is_false()
	assert_bool(card.is_open()).is_true()
	# While a tool needs the view the card is its button, unless the user opens it; after the tool it is back.
	card.set_aside(true)
	assert_bool(card.is_open()).is_false()
	assert_bool(card.is_aside()).is_true()
	assert_bool(card.lacks_room()).is_false()
	open.pressed.emit()
	assert_bool(card.is_open()).is_true()
	card.set_aside(false)
	card.set_aside(true)
	assert_bool(card.is_open()).is_false()
	card.set_aside(false)
	assert_bool(card.is_open()).is_true()
	assert_bool(navigation.is_shown()).is_true()
	shell.close_dialogs()
	shell.queue_free()
	await get_tree().process_frame


## A shell of `size` with the map's card, in `preset`.
func _card_in_shell(size: Vector2i, preset: StringName) -> Array:
	get_window().size = size
	var host: Control = auto_free(Control.new())
	host.size = Vector2(size)
	add_child(host)
	var shell := (load(SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	shell.apply_preset(preset, 1.0)
	var navigation := _navigation(UserSettings.new())
	var card := NavigationCard.new()
	card.setup(navigation, shell, func() -> float: return 0.0)
	shell.set_corner_card(card)
	card.set_process(false)  # the test says where the pointer is
	await get_tree().process_frame
	return [shell, navigation, card]


## T-348: the map is closed until the pointer rests on it, and closes a moment after it has left.
func test_the_small_map_opens_under_the_pointer_and_closes_after_it() -> void:
	var made: Array = await _card_in_shell(Vector2i(1280, 720), &"engineering")
	var card: NavigationCard = made[2]
	assert_bool(card.is_closed()).is_true()
	assert_bool(card.is_open()).is_false()
	assert_float(card.size.x).is_between(140.0, 160.0)
	card.watch(true, 0.05)
	assert_bool(card.is_closed()).append_failure_message("it opened as the pointer only passed").is_true()
	card.watch(false, 0.05)
	card.watch(true, 0.1)
	assert_bool(card.is_closed()).is_true()
	card.watch(true, 0.1)
	assert_bool(card.is_open()).is_true()
	assert_bool(card.is_closed()).is_false()
	var corner := card.get_global_rect().end
	card.watch(false, 0.2)
	assert_bool(card.is_open()).is_true()
	card.watch(true, 0.2)
	card.watch(false, 0.3)
	assert_bool(card.is_open()).is_true()
	card.watch(false, 0.3)
	assert_bool(card.is_closed()).is_true()
	assert_vector(card.get_global_rect().end).is_equal(corner)
	(made[0] as UiShell).close_dialogs()


## T-348: F6 opens the map and gives it the keys; as they leave, it closes.
func test_the_small_map_opens_for_the_keyboard() -> void:
	var made: Array = await _card_in_shell(Vector2i(1280, 720), &"engineering")
	var shell: UiShell = made[0]
	var card: NavigationCard = made[2]
	assert_bool(shell.focus_regions().focus(UiShell.REGION_CORNER)).is_true()
	card.watch(false, 0.01)
	assert_bool(card.is_open()).is_true()
	assert_bool(card.map().has_focus()).is_true()
	for _step in 5:
		card.watch(false, 0.5)
	assert_bool(card.is_open()).is_true()
	shell.focus_regions().focus(UiShell.REGION_VIEW)
	card.watch(false, 0.3)
	card.watch(false, 0.3)
	assert_bool(card.is_closed()).is_true()
	shell.close_dialogs()


## T-348: a train at speed in a curve, in Czech: every caption and value has its width.
func _assert_nothing_cut(card: NavigationCard, what: String) -> void:
	var figures := FigureSet.new()
	figures.of_train = true
	figures.speed_ms = 119.0 / 3.6
	figures.permitted_kmh = 120.0
	figures.gradient = -0.0125
	figures.radius_m = 1703.0
	figures.turn = -1
	figures.cant_mm = 105.0
	figures.deficiency_mm = 121.0
	var marked := FigureMarks.marked("without")
	marked.speed_ms = figures.speed_ms
	marked.permitted_kmh = figures.permitted_kmh
	marked.gradient = figures.gradient
	marked.radius_m = figures.radius_m
	marked.turn = figures.turn
	var locale := TranslationServer.get_locale()
	var view := card.figures_view()
	for language: String in ["cs", "de"]:
		TranslationServer.set_locale(language)
		for shown: FigureSet in [figures, marked, FigureMarks.marked("design")]:
			view.show_figures(shown)
			await get_tree().process_frame
			view.show_figures(shown)
			await get_tree().process_frame
			var room := (view.get_parent() as Control).get_global_rect().grow(0.5)
			for label: Label in view.find_children("*", "Label", true, false):
				if label == view._values.get(FigureText.NEXT_STOP):
					continue
				var words := "%s %s: '%s' is cut" % [what, language, label.text]
				assert_bool(FigureMarks.fits(label)).append_failure_message(words).is_true()
				assert_bool(label.get_global_rect().end.x <= room.end.x).append_failure_message("%s, %s in %s" % [words, label.get_global_rect(), room]).is_true()
	view.show_figures(figures)
	TranslationServer.set_locale(locale)


## T-348: opened by its button over a working tool, the map folds to the button again as the pointer leaves. "Close when the pointer leaves"
## does not close it under the pointer.
func test_the_map_closes_only_when_it_is_left() -> void:
	var made: Array = await _card_in_shell(Vector2i(1280, 720), &"engineering")
	var card: NavigationCard = made[2]
	card.set_aside(true)
	card.open()
	card.watch(true, 1.0)
	assert_bool(card.is_open()).is_true()
	card.watch(false, 0.5)
	assert_bool(card.is_open()).is_false()
	assert_bool(card.is_aside()).is_true()
	card.set_aside(false)
	card.pin_menu().id_pressed.emit(NavigationCard.Pin.HERE)
	card.pin_menu().id_pressed.emit(NavigationCard.Pin.NO)
	assert_bool(card.is_open()).is_true()
	card.watch(true, 1.0)
	assert_bool(card.is_open()).is_true()
	card.watch(false, 0.5)
	assert_bool(card.is_closed()).is_true()
	(made[0] as UiShell).close_dialogs()


## T-384: kept open in a cab that has no room for it, the map opens over a tool only until the pointer leaves it. Folded, its button keeps the keyboard's
## focus when the view is laid out again.
func test_a_map_in_the_way_of_the_desk_goes_back_to_its_button() -> void:
	var made: Array = await _card_in_shell(Vector2i(1280, 800), &"engineering")
	var card: NavigationCard = made[2]
	card.pin_menu().id_pressed.emit(NavigationCard.Pin.HERE)
	card.set_in_cab(true, Vector2(300.0, 300.0))
	assert_bool(card.is_closed()).is_true()
	card.set_aside(true)
	card._open.grab_focus()
	(made[0] as UiShell).place_corner_card()
	assert_bool(card._open.has_focus()).is_true()
	card.open()
	assert_bool(card.is_open()).is_true()
	card._clicked = true  # by the mouse, which does not hold it open
	card.watch(false, 0.5)
	assert_bool(card.is_open()).is_false()
	assert_bool(card.is_aside()).is_true()
	card.set_aside(false)
	assert_bool(card.is_closed()).is_true()
	(made[0] as UiShell).close_dialogs()


## T-348: pinned, the map stays open in the corner, or under the Inspector, or under the Layers, and the choice is kept.
func test_the_map_is_pinned() -> void:
	for preset: StringName in [&"engineering", &"sandbox"]:
		var made: Array = await _card_in_shell(Vector2i(1280, 720), preset)
		var shell: UiShell = made[0]
		var navigation: Navigation = made[1]
		var card: NavigationCard = made[2]
		card._open_pin_menu()
		assert_int(card.pin_menu().item_count).is_equal(5)
		assert_bool(card.pin_menu().is_item_checked(4)).is_true()
		card.pin_menu().hide()
		card.pin_menu().id_pressed.emit(NavigationCard.Pin.HERE)
		card.watch(false, 1.0)
		assert_bool(card.is_open()).is_true()
		assert_bool(card.is_in_panel()).is_false()
		for pin: NavigationCard.Pin in [NavigationCard.Pin.RIGHT, NavigationCard.Pin.LEFT]:
			card.pin_menu().id_pressed.emit(pin)
			await get_tree().process_frame
			await get_tree().process_frame
			var what := "%s, pin %d" % [preset, pin]
			assert_int(navigation.pin()).is_equal(pin)
			assert_bool(card.is_open() and card.is_in_panel()).append_failure_message(what).is_true()
			assert_bool(card.visible).append_failure_message(what).is_false()
			assert_float(card.map().size.y).append_failure_message(what).is_greater(80.0)
			var panel := shell.panel(UiShell.PANEL_INSPECTOR if pin == NavigationCard.Pin.RIGHT else UiShell.PANEL_LAYERS).get_global_rect()
			assert_bool(card.map().get_global_rect().intersects(panel)).append_failure_message(what).is_false()
			assert_bool(card.map().get_global_rect().intersects(shell.ribbon().view_bar().get_global_rect())).append_failure_message(what).is_false()
			await _assert_nothing_cut(card, what)
			card.set_aside(true)
			assert_bool(card.is_open()).append_failure_message(what).is_true()
			card.set_aside(false)
			assert_bool(shell.focus_regions().focus(UiShell.REGION_CORNER)).append_failure_message(what).is_true()
			navigation.set_shown(false)
			assert_bool(card.is_open()).append_failure_message(what).is_false()
			assert_bool(card.visible).append_failure_message(what).is_true()
			navigation.set_shown(true)
			assert_bool(card.is_open()).append_failure_message(what).is_true()
		card.pin_menu().id_pressed.emit(NavigationCard.Pin.NO)
		await get_tree().process_frame
		assert_bool(card.is_closed()).is_true()
		assert_bool(card.is_in_panel()).is_false()
		shell.close_dialogs()


func _key(code: Key) -> void:
	var event := InputEventKey.new()
	event.keycode = code
	event.pressed = true
	_map._gui_input(event)


func test_the_map_from_the_keyboard() -> void:
	_stand(500.0, 0.0)
	var chosen := []
	_map.place_chosen.connect(func(at: Vector2, _reach_m: float) -> void: chosen.append(at))
	_key(KEY_ENTER)
	assert_array(chosen).is_empty()  # the view is there already
	_key(KEY_RIGHT)
	_key(KEY_UP)
	assert_bool(_map.follows()).is_false()
	_key(KEY_ENTER)
	assert_int(chosen.size()).is_equal(1)
	assert_vector(chosen[0]).is_equal_approx(Vector2(700.0, -200.0), Vector2.ONE * NEAR)
	_key(KEY_EQUAL)
	assert_float(_map.width_m()).is_less(1000.0)
	_key(KEY_HOME)
	assert_bool(_map.follows()).is_true()


## At the end of the track there is nothing ahead: the train keeps its direction.
func test_a_train_at_the_end_of_the_track_has_a_direction() -> void:
	var table := PlanFixture.table("a")
	for case: Array in [[1, 1500.0, 1.0], [-1, 500.0, -1.0]]:
		var playback: PlaybackController = auto_free(PlaybackController.new())
		var node: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "t", "cars": [], "length_m": 20.0}))
		playback.bind(table, PlanFixture.run("r", case[0], case[1], 500.0), node, TimelineState.new())
		playback.seek(playback.duration() - 0.001)
		_model.setup(func() -> Array: return [{"id": "a", "name": "Line", "road": false, "table": table}], Callable(), func() -> PlaybackController: return playback)
		var trains := _map._trains_now()
		assert_int(trains.size()).is_equal(1)
		assert_vector(trains[0]["heading"]).is_equal_approx(Vector2(case[2], 0.0), Vector2.ONE * NEAR)


# --- the imagery --------------------------------------------------------------------------------------------------------------------

## A terrain field that has listed one source over a square of tiles.
class Listed extends TerrainField:
	var listing := 1

	func imagery_lists() -> Dictionary:
		var tiles := {}
		for ix in range(-3, 4):
			for iy in range(-3, 4):
				tiles[Vector2i(ix, iy)] = PackedStringArray(["photo"])
		return {0: tiles}

	func imagery_revision() -> int:
		return listing

	func attributions() -> Dictionary:
		return {"photo": "Aerial survey"}


func _imagery(terrain: TerrainField, fetch: Callable) -> MapImagery:
	var imagery: MapImagery = auto_free(MapImagery.new())
	add_child(imagery)
	imagery.setup(terrain)
	imagery.set_fetch_override(fetch)
	return imagery


func _until(done: Callable) -> void:
	for _frame in 600:
		if done.call():
			return
		await get_tree().process_frame


## The tiles come one after the other, the nearest first; each lies where the backend's grid has it, and a new listing reads them again.
func test_the_imagery_comes_tile_by_tile_nearest_first() -> void:
	Origin.set_base_point(0.0, 0.0, 0.0)
	var picture := Image.create(8, 8, false, Image.FORMAT_RGB8)
	picture.fill(Color.RED)
	var asked := []
	var under_way := [0, 0]
	var terrain: Listed = auto_free(Listed.new())
	var imagery := _imagery(terrain, func(level: int, ix: int, iy: int, _revision: int) -> IpcEnvelope:
		asked.append(Vector3i(level, ix, iy))
		under_way[0] += 1
		under_way[1] = maxi(under_way[1], under_way[0])
		await get_tree().process_frame
		under_way[0] -= 1
		var reply := IpcEnvelope.new()
		reply.type = "res"
		reply.blobs = {"image": picture.save_jpg_to_buffer()}
		return reply)
	var keys := imagery.tiles_about(Vector2(100.0, -100.0), 300.0, 1.0)
	assert_int(keys.size()).is_equal(4)
	assert_that(keys[0]).is_equal(Vector3i(0, 0, 0))
	assert_that(MapImagery.rect_of(Vector3i(0, 1, 2))).is_equal(Rect2(512.0, -1536.0, 512.0, 512.0))
	assert_str(imagery.attribution(keys)).is_empty()
	imagery.want(keys)
	await _until(func() -> bool: return keys.all(func(key: Vector3i) -> bool: return imagery.texture(key) != null))
	assert_array(asked).is_equal(keys)
	assert_int(under_way[1]).is_equal(1)
	assert_str(imagery.attribution(keys)).is_equal("Aerial survey")
	imagery.want(keys)
	assert_int(asked.size()).is_equal(4)
	terrain.listing = 2
	imagery.want(keys)
	assert_object(imagery.texture(keys[0])).is_null()
	await _until(func() -> bool: return asked.size() == 8 and imagery.texture(keys[3]) != null)


## A refused tile is asked for again by itself, though the map stands still.
func test_a_refused_tile_is_asked_for_again() -> void:
	Origin.set_base_point(0.0, 0.0, 0.0)
	var asked := []
	var terrain: Listed = auto_free(Listed.new())
	var imagery := _imagery(terrain, func(_level: int, _ix: int, _iy: int, _revision: int) -> IpcEnvelope:
		asked.append(1)
		return null)
	imagery.want([Vector3i(0, 0, 0)] as Array[Vector3i])
	assert_int(asked.size()).is_equal(1)
	imagery.want([Vector3i(0, 0, 0)] as Array[Vector3i])
	assert_int(asked.size()).is_equal(1)
	imagery._refused[Vector3i(0, 0, 0)] = 0.0
	assert_bool(imagery._retry.is_stopped()).is_false()
	imagery._retry.timeout.emit()
	assert_int(asked.size()).is_equal(2)

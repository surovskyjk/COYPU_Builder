extends GdUnitTestSuite
## The map and its card (T-328): pixels and places, north up and turned, the edge marker, the scale, dragging and clicking, how seldom the ground is
## drawn, the choices kept in the settings, and the card's forms in the shell.

const NEAR := 0.01
const SIZE := Vector2(300.0, 200.0)
const SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _model: NavModel
var _map: NavMap
var _place := NavPlace.new()


func before_test() -> void:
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
			var card := NavigationCard.new()
			card.setup(navigation, shell, func() -> float: return above[0])
			shell.set_corner_card(card)
			for room_above: float in [0.0, 110.0]:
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
	get_window().size = Vector2i(64, 64)

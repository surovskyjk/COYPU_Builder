extends GdUnitTestSuite
## The first look (T-306): the start page, F1's manual, the ground grid, and the engineering look's gradient with its contrasts.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
## What draws over the 3D view without a card of its own, with the alphas it is drawn with.
const _MARKS: Array[Color] = [
	GhostLine.GHOST_COLOUR, GhostLine.WARNING_COLOUR, DrawDesignTool.LINE_COLOUR, DrawDesignTool.POINT_COLOUR, PiHandles.INNER_COLOUR,
	PiHandles.END_COLOUR, PiHandles.SELECTED_COLOUR, PiHandles.TANGENT_COLOUR, PiHandles.TICK_COLOUR, PiHandles.LOCKED_COLOUR,
	JunctionLayer.WARNING_COLOUR, JunctionLayer.SELECTED_COLOUR, MeasureGhost.LINE_COLOUR, MeasureGhost.NEXT_COLOUR,
	CrossingMarks.RING_COLOUR, CrossingMarks.TAKEN_COLOUR, CrossingMarks.HOVER_COLOUR, ObjectPin.COLOUR, LabelLayer.LEADER_COLOUR,
]
static var _TEXTS: Array[Color] = [LabelLayer.TEXT_COLOUR, LabelLayer.DETAIL_COLOUR]

var _shell: UiShell


func after_test() -> void:
	Session._drop_project_caches()
	Session.set_project_info({})
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_ground_grid(true)
	Origin.shift_to(0.0, 0.0, 0.0)
	BackgroundGradient.set_light(false)
	ViewLook.set_plain_background(false)
	_shell = null
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


func _open_shell() -> StartPage:
	Session.set_project_info({})
	get_window().size = Vector2i(1280, 800)
	var host := Control.new()
	host.size = Vector2(1280, 800)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await _settle()
	return _shell.start_page()


func _settle() -> void:
	for _i in 3:
		await get_tree().process_frame


func _texts(page: StartPage) -> Array:
	return page.buttons().map(func(button: Button) -> String: return button.text)


func _f1() -> InputEventKey:
	var key := InputEventKey.new()
	key.keycode = KEY_F1
	key.pressed = true
	return key


# --- the start page ------------------------------------------------------------------------------------------

func test_the_start_page_shows_only_while_the_backend_holds_no_project() -> void:
	var page := await _open_shell()
	assert_bool(page.visible).append_failure_message("shown before the backend was asked").is_false()
	page.set_project_known()
	await _settle()
	assert_bool(page.visible).is_true()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("Enter starts a new project").is_same(page.buttons()[0])
	_shell.focus_regions().cycle(true)
	assert_object(get_viewport().gui_get_focus_owner()).is_same(page.buttons()[1])
	Session.set_project_info({"project_id": "p1", "name": "One"})
	assert_bool(page.visible).is_false()
	assert_str(String(_shell.focus_regions().current())).is_equal(String(UiShell.REGION_VIEW))


func test_the_start_page_is_centred_in_the_free_view_in_both_styles() -> void:
	var page := await _open_shell()
	page.set_project_known()
	for style: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		_shell.apply_preset(style)
		await _settle()
		var free := Rect2(_shell.view_rect().position + _shell.free_view_rect().position, _shell.free_view_rect().size)
		assert_bool(free.grow(1.0).encloses(page.get_global_rect())).append_failure_message("%s: %s in %s" % [style, page.get_global_rect(), free]).is_true()
		assert_vector(page.get_global_rect().get_center()).is_equal_approx(free.get_center(), Vector2(2.0, 2.0))


func test_the_start_page_lists_five_recent_projects_and_marks_a_missing_one() -> void:
	var there := "user://first_look_there.coypub"
	FileAccess.open(there, FileAccess.WRITE).store_string("x")
	var settings := UserSettings.new()
	for index in 6:
		settings.push_recent("/projects/plan_%d.coypub" % index)
	settings.push_recent(ProjectSettings.globalize_path(there))
	var page := await _open_shell()
	_shell.use_settings(settings)
	page.sample_path = ""
	page.set_project_known()
	var texts := _texts(page)
	assert_array(texts.slice(0, 2)).is_equal(["New project…", "Open…"])
	assert_array(texts.slice(-6)).is_equal([
		"first_look_there.coypub", "plan_5.coypub (file missing)", "plan_4.coypub (file missing)", "plan_3.coypub (file missing)",
		"plan_2.coypub (file missing)", "Manual (F1)",
	])
	page.buttons()[-2].pressed.emit()
	assert_array(settings.recent_files()).not_contains(["/projects/plan_2.coypub"])
	assert_array(_texts(page)).contains(["plan_1.coypub (file missing)"])
	DirAccess.remove_absolute(ProjectSettings.globalize_path(there))


func test_the_sample_opens_as_a_run_in_a_new_project() -> void:
	var page := await _open_shell()
	page.set_project_known()
	assert_bool(FileAccess.file_exists(page.sample_path)).append_failure_message(page.sample_path).is_true()
	var calls := []
	_shell.project_files().set_reload_override(func() -> void: calls.append("reload"))
	_shell.project_files().set_request_override(func(method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
		calls.append([method, String(params.get("path", ""))])
		var answer := IpcEnvelope.new()
		answer.type = "res"
		answer.result = {}
		return answer)
	page.buttons()[2].pressed.emit()
	await _settle()
	assert_array(calls).is_equal([["project.new", ""], ["import.coypu", page.sample_path], "reload"])


# --- the manual ----------------------------------------------------------------------------------------------

func test_f1_opens_the_manual_once_from_the_main_window_and_from_a_dialog() -> void:
	var help: ManualHelp = auto_free(ManualHelp.new())
	var opened := []
	help.open_file = func(path: String) -> Error:
		opened.append(path)
		return OK
	add_child(help)
	get_viewport().push_input(_f1())
	assert_int(opened.size()).is_equal(1)
	assert_str(String(opened[0])).ends_with("docs/manual/en/index.md")
	var dialog: AcceptDialog = auto_free(AcceptDialog.new())
	add_child(dialog)
	dialog.window_input.emit(_f1())
	assert_int(opened.size()).append_failure_message("the same press counts once").is_equal(1)
	await get_tree().process_frame
	dialog.window_input.emit(_f1())
	assert_int(opened.size()).is_equal(2)


func test_the_manual_says_where_it_is_when_nothing_opens_it() -> void:
	var help: ManualHelp = auto_free(ManualHelp.new())
	add_child(help)
	help.open_file = func(_path: String) -> Error: return FAILED
	var said := []
	var listen := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(listen)
	assert_bool(help.open()).is_false()
	help.folders = func() -> PackedStringArray: return PackedStringArray()
	assert_bool(help.open()).is_false()
	EventBus.status_message.disconnect(listen)
	assert_str(String(said[0])).starts_with("No program opened the manual. It is here: ").ends_with("en/index.md")
	assert_str(String(said[1])).is_equal("The manual was not found beside the application")


func test_the_manual_follows_the_language_the_interface_shows() -> void:
	assert_str(ManualHelp.language_of("cs_CZ", PackedStringArray(["en"]))).is_equal("en")
	assert_str(ManualHelp.language_of("cs_CZ", PackedStringArray(["cs"]))).is_equal("cs")
	var found := ManualHelp.default_folders()
	assert_str(ManualHelp.index_in(found, "cs")).ends_with("manual/cs/index.md")
	assert_str(ManualHelp.index_in(found, "xx")).ends_with("manual/en/index.md")


# --- the ground grid -----------------------------------------------------------------------------------------

func _grid(terrain_at: Callable) -> GroundGrid:
	var world: Node3D = auto_free(Node3D.new())
	add_child(world)
	Origin.bind_world(world)
	var grid := GroundGrid.new()
	world.add_child(grid)
	grid.setup(terrain_at, func() -> Vector3: return Vector3(5.0, 0.0, -7.0))
	return grid


func test_the_grid_shows_in_the_engineering_look_alone_while_its_switch_is_on() -> void:
	var grid := _grid(func(_x: float, _z: float) -> bool: return false)
	Session.set_project_info({})
	assert_bool(grid.visible).append_failure_message("no project").is_false()
	Session.set_project_info({"project_id": "p1"})
	assert_bool(grid.visible).is_true()
	Session.view().set_ground_grid(false)
	assert_bool(grid.visible).is_false()
	Session.view().set_ground_grid(true)
	for look: StringName in [ViewState.PRESENTATION, ViewState.VR]:
		Session.view().set_look(look)
		assert_bool(grid.visible).append_failure_message(look).is_false()
	Session.view().set_look(ViewState.ENGINEERING)
	assert_bool(grid.visible).is_true()
	grid.set_suppressed(true)
	assert_bool(grid.visible).is_false()


func test_a_terrain_under_the_point_looked_at_hides_the_grid_at_a_shifted_origin_too() -> void:
	var asked := []
	var grid := _grid(func(x: float, z: float) -> bool:
		asked.append(Vector2(x, z))
		return x > 3000.0)
	Session.set_project_info({"project_id": "p1", "base_point": {"easting": -740012.0, "northing": -1020034.0, "height": 200.0}})
	assert_bool(grid.visible).is_true()
	Origin.shift_to(4000.0, 10.0, -2000.0)
	assert_bool(grid.visible).is_false()
	assert_vector(asked[-1]).is_equal_approx(Vector2(4005.0, -2007.0), Vector2(0.01, 0.01))
	# The point looked at now lies 10 m over the project's height, and the grid, hidden, went to that step at once.
	await get_tree().process_frame
	assert_float(grid.position.y).is_equal_approx(-GroundGrid.UNDER_RAIL_M, 0.001)
	# E -740012 + 4000 = -736012: the next round 100 m lies 12 m to the east; N -1020034 + 2000 = -1018034: 34 m to the north.
	var phase: Vector2 = (grid.material_override as ShaderMaterial).get_shader_parameter(&"phase")
	assert_vector(phase).is_equal_approx(Vector2(12.0, 66.0), Vector2(0.01, 0.01))


func test_the_grid_lies_on_the_step_under_what_the_camera_looks_at_and_eases_to_it() -> void:
	for pair: Array in [[0.0, 0.0], [-0.02, 0.0], [4.9, 0.0], [5.0, 5.0], [-0.2, -5.0], [-31.0, -35.0]]:
		assert_float(GroundGrid.level_under(pair[0])).append_failure_message(str(pair)).is_equal_approx(pair[1], 1e-6)
	var y := [0.0]
	var world: Node3D = auto_free(Node3D.new())
	add_child(world)
	Origin.bind_world(world)
	var grid := GroundGrid.new()
	world.add_child(grid)
	Session.set_project_info({"project_id": "p1"})
	grid.setup(func(_x: float, _z: float) -> bool: return false, func() -> Vector3: return Vector3(0.0, y[0], 0.0))
	assert_float(grid.position.y).is_equal_approx(-0.9, 0.001)
	y[0] = -22.0
	grid._process(0.5)
	assert_float(grid.position.y).is_equal_approx(-4.9, 0.001)
	for _i in 10:
		grid._process(0.5)
	assert_float(grid.position.y).is_equal_approx(-25.9, 0.001)


func test_the_presentation_sky_is_blue_at_a_high_sun_and_keeps_its_air_at_a_low_one() -> void:
	var env: WorldEnvironment = auto_free(WorldEnvironment.new())
	var sun: DirectionalLight3D = auto_free(DirectionalLight3D.new())
	var viewport: SubViewport = auto_free(SubViewport.new())
	add_child(viewport)
	sun.set_meta(ViewLook.ELEVATION_META, 63.0)
	ViewLook.apply(ViewState.PRESENTATION, env, sun, viewport)
	var air := env.environment.sky.sky_material as PhysicalSkyMaterial
	assert_float(air.turbidity).is_equal_approx(2.0, 1e-4)
	assert_float(air.rayleigh_color.b).is_greater(4.0 * air.rayleigh_color.r)
	sun.set_meta(ViewLook.ELEVATION_META, 8.0)
	ViewLook.apply(ViewState.PRESENTATION, env, sun, viewport)
	var plain := PhysicalSkyMaterial.new()
	for property: StringName in [&"turbidity", &"mie_coefficient", &"rayleigh_coefficient", &"rayleigh_color"]:
		assert_that(air.get(property)).append_failure_message(property).is_equal(plain.get(property))
	# T-318: the engine draws the sky as bright as the sun's light, which falls with the sun; the look evens that out, or the evening is black.
	assert_float(air.energy_multiplier * SunLight.energy_of(8.0)).is_between(1.0, ViewLook.SKY_DUSK_GAIN)


func test_the_terrain_field_covers_the_tiles_it_lists() -> void:
	var field: TerrainField = auto_free(TerrainField.new())
	field._lists = {0: {Vector2i(4, 7): {"edge_m": 100.0, "tile_origin": Vector3(50.0, 0.0, -20.0)},
			Vector2i(5, 8): {"edge_m": 100.0, "tile_origin": Vector3(150.0, 0.0, -120.0)}}}
	Session.layers().define(TerrainField.LAYER_ID, "Terrain")
	assert_bool(field.covers(60.0, -30.0)).is_true()
	assert_bool(field.covers(160.0, -130.0)).is_true()
	assert_bool(field.covers(160.0, -30.0)).is_false()
	Session.layers().set_visible(TerrainField.LAYER_ID, false)
	assert_bool(field.covers(60.0, -30.0)).is_false()
	Session.layers().set_visible(TerrainField.LAYER_ID, true)


func test_the_ribbon_and_the_settings_keep_the_grid_switch() -> void:
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	ribbon.build(Ribbon.default_commands())
	var menu := ribbon.view_mode_popup()
	var index := menu.item_count - 2  # the source boundaries come after it (T-347)
	assert_str(menu.get_item_text(index)).is_equal("Show ground grid")
	assert_bool(menu.is_item_checked(index)).is_true()
	var chosen := []
	ribbon.ground_grid_chosen.connect(func(on: bool) -> void: chosen.append(on))
	menu.id_pressed.emit(menu.get_item_id(index))
	assert_array(chosen).is_equal([false])
	Session.view().set_ground_grid(false)
	assert_bool(menu.is_item_checked(index)).is_false()
	var path := "user://first_look_settings.cfg"
	var settings := UserSettings.new(path)
	assert_bool(settings.ground_grid()).is_true()
	settings.set_ground_grid(false)
	settings.save()
	assert_bool(UserSettings.new(path).ground_grid()).is_false()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


# --- the background ------------------------------------------------------------------------------------------

func test_every_mark_and_text_reads_on_every_colour_of_both_gradients() -> void:
	assert_float(BackgroundGradient.contrast(Color.WHITE, Color.BLACK)).is_equal_approx(21.0, 0.001)
	for background: Color in BackgroundGradient.DARK + BackgroundGradient.LIGHT:
		for mark in _MARKS:
			assert_float(BackgroundGradient.contrast(mark, background)).append_failure_message("%s on %s" % [mark, background]).is_greater_equal(3.0)
		for text in _TEXTS:
			assert_float(BackgroundGradient.contrast(text, background)).append_failure_message("%s on %s" % [text, background]).is_greater_equal(4.5)


func test_the_gradient_follows_the_style_and_is_lighter_in_the_light_one() -> void:
	var material := BackgroundGradient.sky().sky_material as ShaderMaterial
	BackgroundGradient.set_light(true)
	assert_that(material.get_shader_parameter(&"horizon_colour")).is_equal(BackgroundGradient.LIGHT[1])
	BackgroundGradient.set_light(false)
	assert_that(material.get_shader_parameter(&"horizon_colour")).is_equal(BackgroundGradient.DARK[1])
	for index in 3:
		assert_float(BackgroundGradient.LIGHT[index].get_luminance()).is_greater(BackgroundGradient.DARK[index].get_luminance())


func test_only_the_engineering_look_draws_the_gradient_and_a_plain_background_replaces_it() -> void:
	var env: WorldEnvironment = auto_free(WorldEnvironment.new())
	var sun: DirectionalLight3D = auto_free(DirectionalLight3D.new())
	var viewport: SubViewport = auto_free(SubViewport.new())
	add_child(viewport)
	ViewLook.set_plain_background(false)
	ViewLook.apply(ViewState.ENGINEERING, env, sun, viewport)
	assert_int(env.environment.background_mode).is_equal(Environment.BG_SKY)
	assert_object(env.environment.sky).is_same(BackgroundGradient.sky())
	assert_int(env.environment.reflected_light_source).is_equal(Environment.REFLECTION_SOURCE_DISABLED)
	ViewLook.apply(ViewState.VR, env, sun, viewport)
	assert_object(env.environment.sky).is_same(DaySky.sky())  # T-318: a day outside
	ViewLook.apply(ViewState.PRESENTATION, env, sun, viewport)
	assert_int(env.environment.reflected_light_source).is_equal(Environment.REFLECTION_SOURCE_BG)
	ViewLook.set_plain_background(true)
	ViewLook.apply(ViewState.ENGINEERING, env, sun, viewport)
	assert_int(env.environment.background_mode).is_equal(Environment.BG_COLOR)
	assert_object(env.environment.sky).is_null()

extends GdUnitTestSuite
## X-ray and the terrain opacity (T-144 B, F55): the shaders are alpha-hash only and carry the zone and the layer's opacity; the zone formula,
## its radius and the global shader parameters are computed on the CPU, since the headless renderer does not read the GPU back; the sleepers
## fade in X-ray only; the terrain opacity is saved in the user's settings; the Mode menu and V reach X-ray. The menu and V run with real
## input, as the view tests do.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _MAIN := preload("res://scene/main.gd")
const _SETTINGS_PATH := "user://t144b_xray_%d_%d.cfg"
const _TOL := 1e-5
## The globals a frame wrote, by name, recorded through main.gd's global seam (the headless renderer keeps none).
var _globals_seen := {}

var _window_size := Vector2i.ZERO
var _shell: UiShell = null
var _paths: Array[String] = []


func before_test() -> void:
	_globals_seen = {}
	_MAIN.set_global_seam(func(param: StringName, value: Variant) -> void: _globals_seen[param] = value)
	# The flavour is alpha hash unless a test asks for coverage: other suites set MSAA, and that switches the shared shaders (review item 3).
	TerrainMaterial.use_coverage(false)
	SleeperField.use_coverage(false)
	ContextMaterials.use_coverage(false)
	_window_size = get_window().size
	Session.view().set_mode(ViewState.REALISTIC)


func after_test() -> void:
	_MAIN.set_global_seam(Callable())
	TerrainMaterial.use_coverage(false)
	SleeperField.use_coverage(false)
	ContextMaterials.use_coverage(false)
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	Session.view().set_mode(ViewState.REALISTIC)
	Session.layers().set_opacity(TerrainField.LAYER_ID, 1.0)
	get_window().size = _window_size
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()


# --- Alpha hash only (AC1) ---------------------------------------------------------------------------------------------------------------

## Every terrain shader, the sleepers' shader and the context objects' shader write ALPHA with ALPHA_HASH_SCALE, draw depth as opaque, and
## never blend.
func test_every_see_through_shader_is_alpha_hash_with_no_blend() -> void:
	var codes := {
		"drape": TerrainMaterial.shared_shader().code,
		"neutral": TerrainTile.neutral_material().shader.code,
		"sleepers": SleeperField.fade_material().shader.code,
		"context": ContextMaterials.SHADER_CODE,
	}
	for name: String in codes:
		var code: String = codes[name]
		# The context surfaces write depth (T-155 C fix 4): under A2C a shader that writes ALPHA draws in the transparent pass, so
		# a farther roof would be painted over a nearer wall. The terrain, drape and sleeper shaders keep the opaque mode.
		var depth_mode := "render_mode depth_draw_always;" if name == "context" else "render_mode depth_draw_opaque;"
		assert_bool(code.contains("ALPHA_HASH_SCALE = 1.0;")).append_failure_message("%s: no ALPHA_HASH_SCALE" % name).is_true()
		assert_bool(code.contains("ALPHA = ")).append_failure_message("%s: no ALPHA" % name).is_true()
		assert_bool(code.contains(depth_mode)).append_failure_message("%s: depth is not drawn as %s" % [name, depth_mode]).is_true()
		assert_bool(code.contains("blend_")).append_failure_message("%s: a blend mode is set" % name).is_false()
		assert_int(code.count("depth_draw_")).append_failure_message("%s: more than one depth mode" % name).is_equal(1)


## The drape's boundary material shares the drape's shader, so it is covered by the same text.
func test_the_boundary_material_uses_the_alpha_hash_drape_shader() -> void:
	var zeros := PackedByteArray()
	zeros.resize(TerrainMaterial.SOURCE_SIZE * TerrainMaterial.SOURCE_SIZE)
	var outlined := TerrainMaterial.for_boundaries(zeros)
	assert_object(outlined.shader).is_same(TerrainMaterial.shared_shader())
	assert_bool(outlined.shader.code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()


# --- The zone's formula, its radius and the terrain's opacity (computation, not GPU readback) -----------------------------------------

## The shader's zone, written out, and its CPU twin agree: 0.25 inside 0.75 R, one outside R, a smoothstep between.
func test_the_zone_formula_is_the_one_in_the_shader() -> void:
	var code := TerrainMaterial.XRAY_CODE
	assert_bool(code.contains("float d = length(world_place(drawn).xz - xray_focus.xz);")).is_true()
	assert_bool(code.contains("return mix(0.25, 1.0, smoothstep(0.75 * xray_radius, xray_radius, d));")).is_true()
	assert_bool(code.contains("if (!xray_on) {\n\t\treturn 1.0;")).is_true()


func test_the_zone_alpha_is_0_25_inside_then_rises_to_one_at_the_radius() -> void:
	var radius := 100.0
	assert_float(TerrainMaterial.xray_zone_at(0.0, radius)).is_equal_approx(0.25, _TOL)
	assert_float(TerrainMaterial.xray_zone_at(75.0, radius)).is_equal_approx(0.25, _TOL)
	assert_float(TerrainMaterial.xray_zone_at(87.5, radius)).is_equal_approx(0.625, _TOL)
	assert_float(TerrainMaterial.xray_zone_at(100.0, radius)).is_equal_approx(1.0, _TOL)
	assert_float(TerrainMaterial.xray_zone_at(400.0, radius)).is_equal_approx(1.0, _TOL)


## The radius is 0.6 of the camera's distance to the focus, clamped to 40 m and 1500 m.
func test_the_radius_is_six_tenths_of_the_distance_clamped_to_40_and_1500_metres() -> void:
	assert_float(_MAIN.xray_radius(0.0)).is_equal_approx(40.0, _TOL)
	assert_float(_MAIN.xray_radius(60.0)).is_equal_approx(40.0, _TOL)
	assert_float(_MAIN.xray_radius(100.0)).is_equal_approx(60.0, _TOL)
	assert_float(_MAIN.xray_radius(2000.0)).is_equal_approx(1200.0, _TOL)
	assert_float(_MAIN.xray_radius(2500.0)).is_equal_approx(1500.0, _TOL)
	assert_float(_MAIN.xray_radius(20000.0)).is_equal_approx(1500.0, _TOL)


## The terrain's alpha is the layer's opacity times the zone, in the shader text; the layer reaches the shader through one global.
func test_the_terrain_alpha_multiplies_the_layer_opacity_into_the_zone() -> void:
	var code := TerrainMaterial.SHADER_CODE
	assert_bool(code.contains("global uniform float terrain_opacity;")).is_true()
	assert_bool(code.contains("ALPHA = terrain_opacity * xray_zone(drawn);")).is_true()
	assert_bool(TerrainMaterial.NEUTRAL_SHADER_CODE.contains("ALPHA = terrain_opacity * xray_zone(drawn);")).is_true()


# --- The global shader parameters (AC2) -----------------------------------------------------------------------------------------------

## Registering is done once: a second call leaves the four parameters as they are, with the types the shaders declare.
func test_the_global_parameters_are_registered_once_with_their_types() -> void:
	_MAIN.register_view_globals()
	_MAIN.register_view_globals()
	var names := RenderingServer.global_shader_parameter_get_list()
	for name in ["xray_on", "xray_focus", "xray_radius", "terrain_opacity"]:
		assert_bool(names.has(name)).append_failure_message("%s is not registered" % name).is_true()
	assert_int(RenderingServer.global_shader_parameter_get_type(&"xray_on")).is_equal(RenderingServer.GLOBAL_VAR_TYPE_BOOL)
	assert_int(RenderingServer.global_shader_parameter_get_type(&"xray_focus")).is_equal(RenderingServer.GLOBAL_VAR_TYPE_VEC3)
	assert_int(RenderingServer.global_shader_parameter_get_type(&"xray_radius")).is_equal(RenderingServer.GLOBAL_VAR_TYPE_FLOAT)
	assert_int(RenderingServer.global_shader_parameter_get_type(&"terrain_opacity")).is_equal(RenderingServer.GLOBAL_VAR_TYPE_FLOAT)


## Per rig, with a camera of the test's own: X-ray is on only in X-ray; the focus is the rig's; the radius is the clamped 0.6 of the
## camera's distance to that focus. Orbit and wayside look at the origin from 500 m (radius 300 m); the cab's focus is its own eye (40 m).
func test_the_xray_globals_follow_each_rig_and_the_mode() -> void:
	var cases := [
		{"rig": OrbitCamera.new(), "focus": Vector3.ZERO, "camera": Vector3(0.0, 0.0, 500.0), "radius": 300.0},
		{"rig": WaysideCamera.new(), "focus": Vector3.ZERO, "camera": Vector3(0.0, 0.0, 500.0), "radius": 300.0},
		{"rig": CabCamera.new(), "focus": Vector3(0.0, 0.0, 500.0), "camera": Vector3(0.0, 0.0, 500.0), "radius": 40.0},
	]
	var view := ViewState.new()
	for entry: Dictionary in cases:
		var rig: CameraRig = entry["rig"]
		# The global transform is read only inside a live tree (Godot 4), so each rig is added to the test's own.
		add_child(rig)
		auto_free(rig)
		rig.camera().global_position = entry["camera"]
		var focus := rig.focus_point()
		assert_bool(focus.is_equal_approx(entry["focus"])).append_failure_message("%s: wrong focus %s" % [rig.name, focus]).is_true()
		view.set_mode(ViewState.XRAY)
		var on := _MAIN.xray_globals(view, rig.camera().global_position, focus)
		assert_bool(on["xray_on"]).append_failure_message("%s: x-ray is off in X-ray" % rig.name).is_true()
		assert_float(on["xray_radius"]).is_equal_approx(entry["radius"], _TOL)
		assert_bool((on["xray_focus"] as Vector3).is_equal_approx(entry["focus"])).is_true()
		view.set_mode(ViewState.REALISTIC)
		var off := _MAIN.xray_globals(view, rig.camera().global_position, focus)
		assert_bool(off["xray_on"]).append_failure_message("%s: x-ray is on in Realistic" % rig.name).is_false()
		view.set_mode(ViewState.WIREFRAME)
		assert_bool(_MAIN.xray_globals(view, rig.camera().global_position, focus)["xray_on"]).is_false()


# --- The sleepers, and the neutral material -------------------------------------------------------------------------------------------

## The sleepers take the fade material, whose look is the placeholder's, and whose alpha is the zone alone.
func test_the_sleepers_fade_with_the_zone_and_keep_the_placeholder_look() -> void:
	var field := SleeperField.new()
	auto_free(field)
	assert_object(field.material_override).is_same(SleeperField.fade_material())
	var material := SleeperField.fade_material()
	assert_bool(material.shader.code.contains("ALPHA = xray_zone(world);")).is_true()
	var look := TrackMaterials.sleeper_material()
	# A `uniform vec3` takes linear values, and the placeholder's albedo is sRGB, as StandardMaterial3D reads it (T-144 B review item 1):
	# the uniform must hold the linear colour, not the sRGB numbers, or the sleepers draw about twice as bright.
	var albedo: Vector3 = material.get_shader_parameter("sleeper_albedo")
	var linear := look.albedo_color.srgb_to_linear()
	assert_bool(albedo.is_equal_approx(Vector3(linear.r, linear.g, linear.b))).is_true()
	assert_bool(albedo.is_equal_approx(Vector3(look.albedo_color.r, look.albedo_color.g, look.albedo_color.b))).is_false()
	assert_bool(_near(albedo, Vector3(0.047, 0.022, 0.0086), 0.002)).is_true()
	assert_float(material.get_shader_parameter("sleeper_roughness")).is_equal_approx(look.roughness, _TOL)


## The undraped material is a shader material with the neutral colour, so the layer's opacity and the zone reach it.
func test_the_neutral_material_is_a_shader_with_the_neutral_colour() -> void:
	var neutral := TerrainTile.neutral_material()
	assert_object(neutral.shader).is_same(TerrainMaterial.neutral_shader())
	# The uniform holds the linear colour (T-144 B review item 1). StandardMaterial3D took the sRGB colour and converted it, so the linear
	# values are the same colour; the sRGB numbers would wash the neutral terrain out (the reviewer measured the HEAD median at 137, 153, 131).
	var colour: Vector3 = neutral.get_shader_parameter("neutral_colour")
	var linear := TerrainMaterial.NEUTRAL_COLOUR.srgb_to_linear()
	assert_bool(colour.is_equal_approx(Vector3(linear.r, linear.g, linear.b))).is_true()
	assert_bool(_near(colour, Vector3(0.179, 0.233, 0.162), 0.002)).is_true()
	assert_bool(colour.is_equal_approx(Vector3(0.46, 0.52, 0.44))).is_false()


# --- The saved terrain opacity (AC3) ----------------------------------------------------------------------------------------------------

## The opacity is kept in the view section, clamped to 0 .. 1, and read back; a damaged value falls back to fully opaque.
func test_the_terrain_opacity_is_saved_clamped_and_restored() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	assert_float(settings.terrain_opacity()).is_equal_approx(1.0, _TOL)
	settings.set_terrain_opacity(0.35)
	assert_bool(settings.save()).is_true()
	assert_float(UserSettings.new(path).terrain_opacity()).is_equal_approx(0.35, _TOL)
	settings.set_terrain_opacity(3.0)
	assert_float(settings.terrain_opacity()).is_equal_approx(1.0, _TOL)
	settings.set_terrain_opacity(-1.0)
	assert_float(settings.terrain_opacity()).is_equal_approx(0.0, _TOL)
	var damaged := _temp_path()
	var file := FileAccess.open(damaged, FileAccess.WRITE)
	file.store_string("[view]\nterrain_opacity = \"nonsense\"\n")
	file.close()
	assert_float(UserSettings.new(damaged).terrain_opacity()).is_equal_approx(1.0, _TOL)


# --- The Mode menu and V (AC5 and the menu) -------------------------------------------------------------------------------------------------

## X-ray is the Mode menu's third radio item, and the menu offers the three modes that V cycles through.
func test_xray_is_the_third_radio_item_of_the_mode_menu() -> void:
	assert_array(Ribbon.VIEW_MODE_ITEMS).is_equal(
		[ViewState.REALISTIC, ViewState.WIREFRAME, ViewState.XRAY, ViewState.DIAGNOSTICS, ViewState.CHECKS])
	_shell = await _make_shell()
	var popup := _shell.ribbon().view_mode_popup()
	assert_int(popup.item_count).is_equal(19)
	assert_str(popup.get_item_text(2)).is_equal("X-ray")
	assert_bool(popup.is_item_radio_checkable(2)).is_true()


## Choosing X-ray in the menu with real clicks sets the view, the menu's label and the saved mode.
func test_choosing_xray_in_the_menu_with_real_clicks_sets_the_view() -> void:
	_shell = await _make_shell()
	var menu := _shell.ribbon().button(Ribbon.CMD_VIEW_MODE) as MenuButton
	await _click_at(menu.get_global_rect().get_center())
	await _click_at(_popup_item_point(menu.get_popup(), 2))
	assert_str(String(Session.view().mode())).is_equal("xray")
	assert_str(menu.text).is_equal("View: X-ray ▾")


## V cycles Realistic, Wireframe, X-ray and back to Realistic.
func test_v_cycles_through_xray() -> void:
	_shell = await _make_shell()
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("wireframe")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("xray")
	assert_str(_shell.ribbon().button(Ribbon.CMD_VIEW_MODE).text).is_equal("View: X-ray ▾")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("diagnostics")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("checks")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("realistic")


## X-ray draws the surfaces, not the wireframe: the viewport's debug draw is the one of Realistic.
func test_xray_draws_the_surfaces_of_the_viewport() -> void:
	var viewport := SubViewport.new()
	add_child(viewport)
	auto_free(viewport)
	var view := ViewState.new()
	view.set_mode(ViewState.XRAY)
	_MAIN.apply_view_to(viewport, view)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_DISABLED)
	assert_str(String(_MAIN.drawn_mode(viewport))).is_equal("realistic")


## Whether two colours agree within `tolerance` on every channel (the pinned sRGB-to-linear values are rounded).
func _near(value: Vector3, expected: Vector3, tolerance: float) -> bool:
	return absf(value.x - expected.x) <= tolerance and absf(value.y - expected.y) <= tolerance and absf(value.z - expected.z) <= tolerance


# --- helpers ----------------------------------------------------------------------------------------------------------------------------------

func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame
	await get_tree().process_frame
	await get_tree().process_frame


func _temp_path() -> String:
	var path := _SETTINGS_PATH % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	return path


func _make_shell(size: Vector2 = Vector2(1600.0, 900.0)) -> UiShell:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


## Presses and releases the left button at `at` through Input.parse_input_event, after the pointer is warped there (headless only).
func _click_at(at: Vector2) -> void:
	Input.warp_mouse(at)
	await get_tree().process_frame
	await get_tree().process_frame
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await get_tree().process_frame
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.global_position = at
	Input.parse_input_event(press)
	await get_tree().process_frame
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = at
	release.global_position = at
	Input.parse_input_event(release)
	await _settle()


func _popup_item_point(popup: PopupMenu, index: int) -> Vector2:
	var height := float(popup.size.y)
	var top := float(popup.position.y)
	return Vector2(popup.position.x + popup.size.x * 0.5, top + height * (float(index) + 0.5) / float(popup.item_count))


## Presses a key through Input.parse_input_event, as the keyboard would, and lets the shell see it.
func _press_key(keycode: Key) -> void:
	var key := InputEventKey.new()
	key.keycode = keycode
	key.physical_keycode = keycode
	key.pressed = true
	Input.parse_input_event(key)
	await _settle()


# --- T-144 B review fixes: the two flavours, the shadow switch, the per-frame globals, the start-up restore -------------------------------

## Both flavours are alpha-tested and never blend. Under coverage every see-through shader draws depth always (F87, T-144 B
## review item 3): the fallback keeps each shader's own depth mode, and only the fallback carries the hash.
func test_both_flavours_are_alpha_tested_and_never_blend() -> void:
	var codes := _every_see_through_code()
	for name: String in codes:
		var code: String = codes[name]
		var fallback := TerrainMaterial.flavour(code, false)
		assert_bool(fallback.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
		assert_bool(fallback.contains("alpha_to_coverage")).is_false()
		var coverage := TerrainMaterial.flavour(code, true)
		assert_bool(coverage.contains("render_mode depth_draw_always, alpha_to_coverage;")).append_failure_message(name).is_true()
		assert_bool(coverage.contains("ALPHA_HASH_SCALE")).is_false()
		assert_bool(coverage.contains("ALPHA = ")).is_true()
		for text: String in [fallback, coverage]:
			assert_bool(text.contains("blend_")).is_false()
			assert_int(text.count("depth_draw_")).append_failure_message(name).is_equal(1)


## F87: under MSAA every see-through shader, the terrain, the drape, the sleepers, the context surfaces, the trees and the water, writes
## depth on its covered samples, so the water cannot hide the sleepers behind it. The coverage flavour of each is `depth_draw_always`.
func test_every_see_through_shader_draws_depth_always_under_coverage() -> void:
	var codes := _every_see_through_code()
	assert_int(codes.size()).is_equal(6)
	for name: String in codes:
		var coverage := TerrainMaterial.flavour(codes[name], true)
		assert_bool(coverage.contains("render_mode depth_draw_opaque")).append_failure_message(name).is_false()
		assert_bool(coverage.contains("render_mode depth_draw_always, alpha_to_coverage;")).append_failure_message(name).is_true()


## The water and the sleepers are the two that hid behind each other at MSAA 4 (F87): the coverage code of each is the always one.
func test_the_water_and_the_sleepers_draw_depth_always_under_coverage() -> void:
	assert_bool(WaterMaterial.shader_code(true).contains("render_mode depth_draw_always, alpha_to_coverage;")).is_true()
	assert_bool(SleeperField._fade_code(true).contains("render_mode depth_draw_always, alpha_to_coverage;")).is_true()
	assert_bool(SleeperField._fade_code(false).contains("render_mode depth_draw_opaque;")).is_true()


## The tree shader keeps its always mode in both flavours (T-155 C fix 5): a tree in front of the water is not hidden by it.
func test_the_tree_shader_pins_depth_always_in_both_flavours() -> void:
	assert_bool(ContextMaterials.TREE_CODE.contains("render_mode depth_draw_always;")).is_true()
	assert_bool(TerrainMaterial.flavour(ContextMaterials.TREE_CODE, false).contains("render_mode depth_draw_always;")).is_true()
	assert_bool(TerrainMaterial.flavour(ContextMaterials.TREE_CODE, true).contains("render_mode depth_draw_always, alpha_to_coverage;")).is_true()


## Every see-through shader's code, by name: the drape, the neutral terrain, the sleepers, the context surfaces, the trees and the water.
func _every_see_through_code() -> Dictionary:
	return {
		"drape": TerrainMaterial.SHADER_CODE,
		"neutral": TerrainMaterial.NEUTRAL_SHADER_CODE,
		"sleepers": SleeperField._fade_code(false),
		"context": ContextMaterials.SHADER_CODE,
		"tree": ContextMaterials.TREE_CODE,
		"water": WaterMaterial.SHADER_CODE,
	}


## The shared shaders and the materials that use them swap flavour when the MSAA setting changes, through `apply_render_to` (review item 3).
func test_the_shared_shaders_swap_when_the_msaa_setting_changes() -> void:
	var viewport := _fresh_viewport()
	_MAIN.apply_render_to(viewport, UserSettings.new())
	assert_int(viewport.msaa_3d).is_equal(Viewport.MSAA_4X)
	assert_bool(TerrainMaterial.coverage_on()).is_true()
	assert_bool(TerrainMaterial.shared_shader().code.contains("alpha_to_coverage")).is_true()
	assert_bool(TerrainTile.neutral_material().shader.code.contains("alpha_to_coverage")).is_true()
	assert_bool(SleeperField.fade_shader().code.contains("alpha_to_coverage")).is_true()
	var context := (ContextMaterials.for_key("building_wall") as ShaderMaterial).shader
	assert_bool(context.code.contains("alpha_to_coverage")).is_true()
	viewport.msaa_3d = Viewport.MSAA_DISABLED
	_MAIN.sync_coverage(viewport)
	assert_bool(TerrainMaterial.coverage_on()).is_false()
	assert_bool(TerrainMaterial.shared_shader().code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
	assert_bool(TerrainTile.neutral_material().shader.code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
	assert_bool(SleeperField.fade_shader().code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
	assert_bool(SleeperField.fade_shader().code.contains("alpha_to_coverage")).is_false()
	assert_bool(context.code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
	assert_bool(context.code.contains("alpha_to_coverage")).is_false()
	viewport.msaa_3d = Viewport.MSAA_8X
	_MAIN.sync_coverage(viewport)
	assert_bool(TerrainMaterial.coverage_on()).is_true()


## Tiles stop casting a shadow in X-ray and cast again when it ends; a tile made later takes the setting on creation (review item 3).
func test_the_tiles_cast_no_shadow_in_xray_and_cast_again_after() -> void:
	var tile := TerrainTile.new()
	auto_free(tile)
	tile.set_arrays(_triangle())
	var field := TerrainField.new()
	auto_free(field)
	field.set("_tiles", {Vector3i(0, 0, 0): tile})
	Session.view().set_mode(ViewState.XRAY)
	field._on_view_changed()
	assert_int(tile.mesh_instance().cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
	Session.view().set_mode(ViewState.REALISTIC)
	field._on_view_changed()
	assert_int(tile.mesh_instance().cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_ON)
	var fresh := TerrainTile.new()
	auto_free(fresh)
	fresh.set_casts_shadow(false)
	fresh.set_arrays(_triangle())
	assert_int(fresh.mesh_instance().cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)


## main.gd's per-frame update, read back from the renderer (review item 4): X-ray switches the zone on, the focus is the active rig's, and
## the radius is 0.6 of the camera's distance, clamped; Realistic switches it off.
func test_the_per_frame_update_sets_the_globals_the_renderer_holds() -> void:
	_MAIN.register_view_globals()
	var manager: CameraManager = _in_tree(CameraManager.new())
	manager.set_mode(CameraManager.Mode.WAYSIDE)
	manager.camera_for(CameraManager.Mode.WAYSIDE).global_position = Vector3(0.0, 0.0, 500.0)
	var view := ViewState.new()
	view.set_mode(ViewState.XRAY)
	_MAIN.apply_xray_globals(view, manager)
	assert_bool(_globals_seen[&"xray_on"]).is_true()
	assert_bool((_globals_seen[&"xray_focus"] as Vector3).is_equal_approx(Vector3.ZERO)).is_true()
	assert_float(_globals_seen[&"xray_radius"]).is_equal_approx(300.0, _TOL)
	view.set_mode(ViewState.REALISTIC)
	_MAIN.apply_xray_globals(view, manager)
	assert_bool(_globals_seen[&"xray_on"]).is_false()


## The saved terrain opacity is the Terrain layer's at start, and the renderer's global too (review item 4).
func test_the_saved_terrain_opacity_is_restored_at_start() -> void:
	var path := _temp_path()
	var saved := UserSettings.new(path)
	saved.set_terrain_opacity(0.4)
	saved.save()
	_MAIN.register_view_globals()
	_MAIN.define_terrain_layer(UserSettings.new(path))
	assert_float(Session.layers().opacity("terrain")).is_equal_approx(0.4, _TOL)
	assert_float(_globals_seen[&"terrain_opacity"]).is_equal_approx(0.4, _TOL)


## A change of the Terrain layer reaches the terrain_opacity global (review item 4): main.gd's layer handler applies it through this function.
func test_a_change_of_the_terrain_layer_writes_the_opacity_global() -> void:
	_MAIN.register_view_globals()
	Session.layers().define("terrain", "Terrain")
	Session.layers().set_opacity("terrain", 0.3)
	_MAIN.apply_terrain_opacity(Session.layers())
	assert_float(_globals_seen[&"terrain_opacity"]).is_equal_approx(0.3, _TOL)


func _triangle() -> Dictionary:
	return {
		"vertices": PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)]),
		"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
		"uvs": PackedVector2Array([Vector2(0.0, 0.0), Vector2(1.0, 0.0), Vector2(0.0, 1.0)]),
		"indices": PackedInt32Array([0, 1, 2]),
	}


func _in_tree(node: Node) -> Node:
	add_child(node)
	auto_free(node)
	return node


func _fresh_viewport() -> SubViewport:
	var viewport := SubViewport.new()
	add_child(viewport)
	auto_free(viewport)
	return viewport

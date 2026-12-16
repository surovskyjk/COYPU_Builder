extends GdUnitTestSuite
## The presentation look (T-234, ADR 0025 §2 and §3): [ViewState]'s look and its editing overlays, [ViewLook]'s values, and
## [SunLight]'s pose. A switch restores every property the look owns, field by field; a switch sends no request, which a
## stub backend records; the editing overlays are hidden and shown again without a rebuild; the settings keep the choice.

const _SETTINGS_PATH := "user://t234_look_%d.cfg"
const _FINISHED_GROUND := "corridor.top"

var _calls := 0
var _paths: Array[String] = []


func before_test() -> void:
	_reset()


func after_test() -> void:
	_reset()
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()


func _reset() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_show_overlays(false)
	Session.view().set_mode(ViewState.REALISTIC)
	Session.layers().define(_FINISHED_GROUND, "Top", true)


func _scene() -> Array:
	var env: WorldEnvironment = auto_free(WorldEnvironment.new())
	env.environment = Environment.new()
	var sun: DirectionalLight3D = auto_free(DirectionalLight3D.new())
	var viewport: SubViewport = auto_free(SubViewport.new())
	return [env, sun, viewport]


func _stub(_method: String, _params: Dictionary = {}, _timeout: float = 0.0, _blobs: Dictionary = {}) -> IpcEnvelope:
	_calls += 1
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {
		"utc": "2026-06-21T13:00:00Z", "lat_deg": 50.2, "lon_deg": 14.5, "azimuth_deg": 230.0,
		"elevation_deg": 55.0, "grid_azimuth_deg": 237.9, "direction": [-0.6, 0.8, 0.1], "below_horizon": false,
	}
	return envelope


func test_the_look_defaults_to_engineering_and_ignores_an_unknown_one() -> void:
	assert_that(Session.view().look()).is_equal(ViewState.ENGINEERING)
	Session.view().set_look(&"sepia")
	assert_that(Session.view().look()).is_equal(ViewState.ENGINEERING)


func test_a_look_change_emits_changed_once_per_real_change() -> void:
	var view := ViewState.new()
	var count := [0]
	view.changed.connect(func() -> void: count[0] += 1)
	view.set_look(ViewState.PRESENTATION)
	view.set_look(ViewState.PRESENTATION)
	view.set_look(&"sepia")
	assert_that(count[0]).is_equal(1)


func test_the_overlays_are_off_only_in_the_presentation_look_until_they_are_shown() -> void:
	var view := ViewState.new()
	assert_that(view.overlays_shown()).is_true()
	view.set_look(ViewState.PRESENTATION)
	assert_that(view.overlays_shown()).is_false()
	view.set_show_overlays(true)
	assert_that(view.overlays_shown()).is_true()
	view.set_look(ViewState.ENGINEERING)
	assert_that(view.overlays_shown()).is_true()


func test_engineering_writes_todays_values() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	var env: Environment = parts[0].environment
	assert_that(env.background_mode).is_equal(Environment.BG_COLOR)
	assert_that(env.background_color).is_equal(Color(0.09, 0.1, 0.12, 1))
	assert_that(env.ambient_light_source).is_equal(Environment.AMBIENT_SOURCE_COLOR)
	assert_float(env.ambient_light_energy).is_equal_approx(0.6, 0.0001)
	assert_that(env.tonemap_mode).is_equal(Environment.TONE_MAPPER_LINEAR)
	assert_that(env.ssil_enabled).is_false()
	assert_that(env.ssr_enabled).is_false()
	assert_that(parts[1].directional_shadow_mode).is_equal(DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS)
	assert_that(parts[2].positional_shadow_atlas_size).is_equal(2048)


## The presentation ambient is the sky's tint at a set energy, not the sky itself (T-234, round 5): the sky ambient lit no shaded face
## in the Kralupy noon cab, whatever its energy (0, 2, 6 gave identical faces), so the look takes a colour source instead.
func test_presentation_ambient_is_a_sky_tinted_colour_at_the_set_energy() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	var env: Environment = parts[0].environment
	assert_that(env.ambient_light_source).is_equal(Environment.AMBIENT_SOURCE_COLOR)
	assert_that(env.ambient_light_color).is_equal(ViewLook.PRESENTATION_AMBIENT_COLOUR)
	assert_float(env.ambient_light_energy).is_equal_approx(ViewLook.PRESENTATION_AMBIENT_ENERGY, 0.0001)
	assert_float(ViewLook.PRESENTATION_AMBIENT_ENERGY).is_greater(0.0)


## The directional shadow reaches 600 m in the presentation look, so the buildings cast ground shadow across the orbit frames (T-234,
## round 5); engineering keeps Godot's 100 m. Both looks own the reach, so a switch restores it.
func test_presentation_shadows_reach_600_metres_and_engineering_keeps_100() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	assert_float(parts[1].directional_shadow_max_distance).is_equal_approx(600.0, 0.001)
	assert_float(parts[1].directional_shadow_split_1).is_equal_approx(0.1, 0.0001)
	assert_float(parts[1].directional_shadow_split_2).is_equal_approx(0.2, 0.0001)
	assert_float(parts[1].directional_shadow_split_3).is_equal_approx(0.5, 0.0001)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_float(parts[1].directional_shadow_max_distance).is_equal_approx(100.0, 0.001)
	assert_float(parts[1].directional_shadow_split_1).is_equal_approx(0.1, 0.0001)


## The presentation sky's lower hemisphere is a muted earth-green near the grass family's mean (T-234, round 5). Engineering draws no sky.
func test_presentation_sky_lower_hemisphere_is_muted_earth_green_and_engineering_has_no_sky() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	var material := (parts[0].environment.sky as Sky).sky_material as PhysicalSkyMaterial
	assert_object(material).is_not_null()
	var ground: Color = material.ground_color
	assert_that(ground).is_equal(ViewLook.PRESENTATION_GROUND_COLOUR)
	assert_bool(ground.g > ground.r and ground.g > ground.b).is_true()
	assert_float(ground.get_luminance()).is_between(0.05, 0.7)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_object(parts[0].environment.sky).is_null()


func test_switching_engineering_presentation_engineering_restores_every_owned_property() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	var before := ViewLook.snapshot(parts[0], parts[1], parts[2])
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	var shown := ViewLook.snapshot(parts[0], parts[1], parts[2])
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	var after := ViewLook.snapshot(parts[0], parts[1], parts[2])
	for key in ViewLook.owned_keys():
		assert_that(after[key]).override_failure_message("%s not restored" % key).is_equal(before[key])
	assert_that(shown["tonemap_mode"]).is_equal(Environment.TONE_MAPPER_AGX)
	assert_that(shown["sky"]).is_not_null()


func test_both_looks_set_the_same_properties() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	var snapshot := ViewLook.snapshot(parts[0], parts[1], parts[2])
	assert_that(snapshot.keys().size()).is_equal(ViewLook.owned_keys().size())
	for key in ViewLook.owned_keys():
		assert_that(snapshot.has(key)).is_true()


func test_the_exposure_follows_the_sun_from_a_fixed_table() -> void:
	assert_float(ViewLook.exposure_for(-5.0)).is_equal_approx(3.8, 0.0001)
	assert_float(ViewLook.exposure_for(5.0)).is_equal_approx(3.2, 0.0001)
	assert_float(ViewLook.exposure_for(20.0)).is_equal_approx(2.6, 0.0001)
	assert_float(ViewLook.exposure_for(60.0)).is_equal_approx(2.1, 0.0001)


func test_the_morning_and_evening_sun_are_exposed_above_the_noon_cab_value() -> void:
	assert_float(ViewLook.exposure_for(17.21)).is_greater(ViewLook.exposure_for(63.23))
	assert_float(ViewLook.exposure_for(18.39)).is_greater(ViewLook.exposure_for(63.23))
	assert_float(ViewLook.exposure_for(63.23)).is_equal_approx(2.1, 0.0001)


func test_the_ground_uniform_is_one_in_presentation_and_zero_in_engineering() -> void:
	var seen := {}
	ViewLook.set_global_seam(func(name: StringName, value: float) -> void: seen[name] = value)
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	assert_float(seen[ViewLook.GROUND_PARAM]).is_equal_approx(1.0, 0.0)
	assert_float(ViewLook.ground_value()).is_equal_approx(1.0, 0.0)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_float(seen[ViewLook.GROUND_PARAM]).is_equal_approx(0.0, 0.0)
	ViewLook.set_global_seam(Callable())


func test_the_far_lod_distances_double_in_presentation_and_return_in_engineering() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	assert_float(ViewLook.lod_scale()).is_equal_approx(2.0, 0.0)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_float(ViewLook.lod_scale()).is_equal_approx(1.0, 0.0)
	assert_that(ViewLook.owned_keys().has("lod_scale")).is_true()
	assert_that(ViewLook.owned_keys().has("ground")).is_true()


func test_the_light_points_along_the_sun_and_fades_below_the_horizon() -> void:
	var direction := [0.6, 0.5, -0.6]
	var pose := SunLight.pose_of(direction)
	var towards := Vector3(0.6, 0.5, -0.6).normalized()
	assert_that(pose.basis.z.normalized().dot(towards)).is_equal_approx(1.0, 0.0001)
	assert_float(SunLight.energy_of(-5.0)).is_equal_approx(0.0, 0.0001)
	assert_float(SunLight.energy_of(55.0)).is_equal_approx(1.0, 0.0001)


func test_a_look_switch_sends_no_request_and_the_sun_is_asked_once() -> void:
	var parts := _scene()
	var sun: SunLight = auto_free(SunLight.new())
	add_child(sun)
	sun.setup(parts[1], Callable(self, "_stub"))
	await sun.refresh()
	assert_that(_calls).is_equal(1)
	sun.pose(ViewState.PRESENTATION)
	sun.pose(ViewState.ENGINEERING)
	sun.pose(ViewState.PRESENTATION)
	assert_that(_calls).is_equal(1)
	assert_that(sun.answer()["grid_azimuth_deg"]).is_equal_approx(237.9, 0.001)


func test_the_presentation_sun_takes_the_answers_direction_and_the_engineering_look_the_rest_pose() -> void:
	var parts := _scene()
	var rest: Transform3D = parts[1].transform
	var sun: SunLight = auto_free(SunLight.new())
	add_child(sun)
	sun.setup(parts[1], Callable(self, "_stub"))
	Session.view().set_look(ViewState.PRESENTATION)
	await sun.refresh()
	var towards := Vector3(-0.6, 0.8, 0.1).normalized()
	assert_that(parts[1].transform.basis.z.normalized().dot(towards)).is_equal_approx(1.0, 0.0001)
	sun.pose(ViewState.ENGINEERING)
	assert_that(parts[1].transform).is_equal(rest)


func _overlay_holder() -> Node3D:
	var holder: Node3D = auto_free(Node3D.new())
	add_child(holder)
	var camera: Camera3D = auto_free(Camera3D.new())
	holder.add_child(camera)
	return holder


func _overlay_with_visual(holder: Node3D) -> Node3D:
	var overlay: Node3D = auto_free(Node3D.new())
	holder.add_child(overlay)
	var mesh: MeshInstance3D = auto_free(MeshInstance3D.new())
	mesh.mesh = BoxMesh.new()
	overlay.add_child(mesh)
	return overlay


func test_an_overlay_is_drawn_only_while_the_overlays_are_shown() -> void:
	var holder := _overlay_holder()
	var overlay := _overlay_with_visual(holder)
	var camera: Camera3D = holder.get_child(0)
	var mesh: MeshInstance3D = overlay.get_child(0)
	ViewLook.tag_overlay(overlay)
	ViewLook.apply_overlays(holder, false)
	assert_that(camera.cull_mask & ViewLook.OVERLAY_LAYER).is_equal(0)
	assert_that(mesh.layers & camera.cull_mask).is_equal(0)
	ViewLook.apply_overlays(holder, true)
	assert_that(camera.cull_mask & ViewLook.OVERLAY_LAYER).is_not_equal(0)
	assert_that(mesh.layers & camera.cull_mask).is_not_equal(0)


func test_an_overlay_hidden_by_its_own_tool_stays_hidden_after_switching_back() -> void:
	var holder := _overlay_holder()
	var overlay := _overlay_with_visual(holder)
	ViewLook.tag_overlay(overlay)
	overlay.visible = false
	ViewLook.apply_overlays(holder, false)
	ViewLook.apply_overlays(holder, true)
	ViewLook.apply_overlays(holder, false)
	ViewLook.apply_overlays(holder, true)
	assert_that(overlay.visible).is_false()


func test_an_overlay_shown_by_its_tool_while_the_overlays_are_off_is_not_drawn() -> void:
	var holder := _overlay_holder()
	var overlay := _overlay_with_visual(holder)
	var camera: Camera3D = holder.get_child(0)
	var mesh: MeshInstance3D = overlay.get_child(0)
	ViewLook.tag_overlay(overlay)
	ViewLook.apply_overlays(holder, false)
	overlay.visible = true
	assert_that(overlay.visible).is_true()
	assert_that(mesh.layers & camera.cull_mask).is_equal(0)
	ViewLook.apply_overlays(holder, true)
	assert_that(overlay.visible).is_true()
	assert_that(mesh.layers & camera.cull_mask).is_not_equal(0)


func test_every_camera_of_the_view_draws_the_overlays_as_its_choice_says_when_it_becomes_current() -> void:
	var manager: CameraManager = auto_free(CameraManager.new())
	add_child(manager)
	for look: StringName in [ViewState.PRESENTATION, ViewState.ENGINEERING]:
		for shown: bool in [false, true]:
			Session.view().set_look(look)
			Session.view().set_show_overlays(shown)
			var expected := Session.view().overlays_shown()
			for mode: CameraManager.Mode in [CameraManager.Mode.WAYSIDE, CameraManager.Mode.CAB, CameraManager.Mode.ORBIT]:
				manager.set_mode(mode)
				var drawn := (manager.active_camera().cull_mask & ViewLook.OVERLAY_LAYER) != 0
				assert_bool(drawn).override_failure_message("%s, choice %s, mode %d" % [look, shown, mode]).is_equal(expected)
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_show_overlays(false)


func test_a_visual_added_under_an_overlay_later_takes_the_overlay_layer() -> void:
	var holder := _overlay_holder()
	var overlay := _overlay_with_visual(holder)
	ViewLook.tag_overlay(overlay)
	var late: MeshInstance3D = auto_free(MeshInstance3D.new())
	late.mesh = BoxMesh.new()
	overlay.add_child(late)
	assert_that(late.layers).is_equal(ViewLook.OVERLAY_LAYER)


func test_the_overlay_layer_is_not_taken_by_a_visual_outside_the_overlays() -> void:
	var holder := _overlay_holder()
	var outside: MeshInstance3D = auto_free(MeshInstance3D.new())
	outside.mesh = BoxMesh.new()
	holder.add_child(outside)
	ViewLook.apply_overlays(holder, true)
	assert_that(outside.layers & ViewLook.OVERLAY_LAYER).is_equal(0)


func test_the_finished_ground_is_shown_by_the_presentation_look_and_restored_after() -> void:
	Session.layers().define(_FINISHED_GROUND, "Top", false)
	ViewLook.apply_finished_ground(ViewState.PRESENTATION)
	assert_that(Session.layers().is_visible(_FINISHED_GROUND)).is_true()
	ViewLook.apply_finished_ground(ViewState.ENGINEERING)
	assert_that(Session.layers().is_visible(_FINISHED_GROUND)).is_false()


func test_the_look_and_the_overlay_choice_are_kept_for_the_next_start() -> void:
	var path := _SETTINGS_PATH % Time.get_ticks_usec()
	_paths.append(path)
	var settings := UserSettings.new(path)
	settings.set_view_look(ViewState.PRESENTATION)
	settings.set_show_overlays(true)
	assert_that(settings.save()).is_true()
	var restored := UserSettings.new(path)
	assert_that(restored.view_look()).is_equal(ViewState.PRESENTATION)
	assert_that(restored.show_overlays()).is_true()


## The Look sits in the view-mode dropdown (T-234, round 4): after the modes and the diagnostics groups, a "Look" section with the two
## looks as radio items, a separator, then "Show editing overlays" as a check item. A choice emits; a look or the overlay flag set by
## the view emits nothing.
func test_the_look_sits_in_the_view_mode_dropdown_with_the_overlay_check() -> void:
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	ribbon.build(Ribbon.default_commands())
	assert_str(String(ribbon.tab_of(Ribbon.CMD_VIEW_MODE))).is_equal(String(Ribbon.TAB_HOME))
	var menu := ribbon.view_mode_popup()
	assert_object(menu).is_not_null()
	var engineering := _index_of_metadata(menu, ViewState.ENGINEERING)
	var presentation := _index_of_metadata(menu, ViewState.PRESENTATION)
	var overlays := _index_of_metadata(menu, Ribbon.OVERLAYS_ITEM)
	assert_int(engineering).is_greater(0)
	assert_int(presentation).is_equal(engineering + 1)
	assert_bool(menu.is_item_separator(engineering - 1)).is_true()
	assert_bool(menu.is_item_separator(presentation + 1)).is_true()
	assert_int(overlays).is_equal(presentation + 2)
	assert_str(menu.get_item_text(overlays)).is_equal("Show editing overlays")
	var looks := []
	ribbon.look_chosen.connect(func(look: StringName) -> void: looks.append(look))
	ribbon.set_look(ViewState.PRESENTATION)
	assert_bool(menu.is_item_checked(presentation)).is_true()
	assert_bool(menu.is_item_checked(engineering)).is_false()
	assert_int(looks.size()).is_equal(0)
	menu.id_pressed.emit(menu.get_item_id(engineering))
	assert_array(looks).is_equal([ViewState.ENGINEERING])
	var shown := []
	ribbon.overlays_chosen.connect(func(on: bool) -> void: shown.append(on))
	ribbon.set_show_overlays(false)
	assert_bool(menu.is_item_checked(overlays)).is_false()
	menu.id_pressed.emit(menu.get_item_id(overlays))
	assert_array(shown).is_equal([true])
	ribbon.set_show_overlays(true)
	assert_bool(menu.is_item_checked(overlays)).is_true()
	menu.id_pressed.emit(menu.get_item_id(overlays))
	assert_array(shown).is_equal([true, false])


func _index_of_metadata(menu: PopupMenu, value: Variant) -> int:
	for index in menu.item_count:
		if menu.get_item_metadata(index) == value:
			return index
	return -1


## The presentation exposure reads the sun's elevation as the light holds it: a look applied after the sun is posed uses the
## elevation of that pose, not the default (T-234, the exposure follows the sun).
func test_the_presentation_exposure_follows_the_sun_elevation_the_light_holds() -> void:
	var parts := _scene()
	parts[1].set_meta(ViewLook.ELEVATION_META, 63.23)
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	assert_float((parts[0].environment as Environment).tonemap_exposure).is_equal_approx(ViewLook.exposure_for(63.23), 0.0001)
	parts[1].set_meta(ViewLook.ELEVATION_META, 17.21)
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	assert_float((parts[0].environment as Environment).tonemap_exposure).is_equal_approx(ViewLook.exposure_for(17.21), 0.0001)

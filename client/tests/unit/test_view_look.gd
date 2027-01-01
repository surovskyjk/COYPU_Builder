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
	assert_that(env.background_mode).is_equal(Environment.BG_SKY)  # T-306: the gradient, over the colour captures measure against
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
func test_presentation_sky_lower_hemisphere_is_muted_earth_green_and_engineering_has_its_own() -> void:
	var parts := _scene()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	var material := (parts[0].environment.sky as Sky).sky_material as PhysicalSkyMaterial
	assert_object(material).is_not_null()
	var ground: Color = material.ground_color
	# T-306: a sky drawn brighter darkens it by as much, so the ground shows in the colour chosen for it.
	var shown := ViewLook.ground_colour(1.0)
	assert_bool(shown.is_equal_approx(ViewLook.PRESENTATION_GROUND_COLOUR)).append_failure_message(str(shown)).is_true()
	shown = Color(ground.srgb_to_linear() * material.energy_multiplier * SunLight.energy_of(ViewLook._elevation_of(parts[1])), 1.0).linear_to_srgb()
	assert_bool(shown.is_equal_approx(ViewLook.PRESENTATION_GROUND_COLOUR)).append_failure_message(str(shown)).is_true()
	assert_bool(ground.g > ground.r and ground.g > ground.b).is_true()
	assert_float(ground.get_luminance()).is_between(0.05, 0.7)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_object(parts[0].environment.sky).is_same(BackgroundGradient.sky())  # T-306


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


## T-245, criterion 6 (F188): the presentation look owns the background colour. Entered from engineering and from VR it gives the same
## colour, whatever was there before, and each look it is left for writes its own back.
func test_presentation_gives_the_same_background_from_every_look_and_each_look_left_restores_its_own() -> void:
	var parts := _scene()
	var env: Environment = parts[0].environment
	var entered := []
	for before: StringName in [ViewState.ENGINEERING, ViewState.VR]:
		ViewLook.apply(before, parts[0], parts[1], parts[2])
		var own := env.background_color
		env.background_color = Color(0.7, 0.2, 0.2, 1)
		ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
		entered.append(env.background_color)
		ViewLook.apply(before, parts[0], parts[1], parts[2])
		assert_that(env.background_color).override_failure_message(String(before)).is_equal(own)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_that(entered[0]).is_equal(ViewLook.PRESENTATION_BACKGROUND)
	assert_that(entered[1]).is_equal(entered[0])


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
	assert_bool(ribbon.view_bar().is_ancestor_of(ribbon.button(Ribbon.CMD_VIEW_MODE))).is_true()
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


## The VR look (T-237, contract 8, acceptance 7): each switch of `vr_look.json` is the property it names, read back from the scene.
func _vr_values(parts: Array) -> Dictionary:
	var env: Environment = parts[0].environment
	var sun: DirectionalLight3D = parts[1]
	var viewport: SubViewport = parts[2]
	var cascades := {
		DirectionalLight3D.SHADOW_ORTHOGONAL: 1, DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS: 2, DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS: 4,
	}
	var samples := {Viewport.MSAA_DISABLED: 0, Viewport.MSAA_2X: 2, Viewport.MSAA_4X: 4, Viewport.MSAA_8X: 8}
	return {
		"msaa": samples[viewport.msaa_3d], "taa": viewport.use_taa, "vrs_xr": viewport.vrs_mode == Viewport.VRS_XR,
		"shadow_size": ViewLook.shadow_size(), "shadow_cascades": cascades[sun.directional_shadow_mode],
		"soft_shadows": sun.light_angular_distance > 0.0 and ViewLook.soft_shadow_quality() != RenderingServer.SHADOW_QUALITY_HARD,
		"ssao": env.ssao_enabled, "ssil": env.ssil_enabled, "ssr": env.ssr_enabled, "glow": env.glow_enabled,
		"volumetric_fog": env.volumetric_fog_enabled, "render_scale": viewport.scaling_3d_scale,
		"terrain_lod_scale": ViewLook.terrain_lod_scale(), "context_lod_scale": ViewLook.context_lod_scale(),
		"vegetation_far_m": ViewLook.vegetation_far_m(),
	}


## Acceptance 7: the VR look matches `vr_look.json` property by property.
func test_the_vr_look_matches_its_table_property_by_property() -> void:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(ViewLook.VR_TABLE_PATH))
	assert_bool(parsed is Dictionary).is_true()
	var table: Dictionary = parsed
	assert_array(table.keys()).contains_exactly_in_any_order(ViewLook.VR_KEYS)
	var parts := _scene()
	ViewLook.apply(ViewState.VR, parts[0], parts[1], parts[2])
	var values := _vr_values(parts)
	for key: String in table:
		var wanted: Variant = table[key]
		if wanted is bool:
			assert_bool(bool(values[key])).override_failure_message("%s" % key).is_equal(wanted)
		else:
			assert_float(float(values[key])).override_failure_message("%s" % key).is_equal_approx(float(wanted), 1e-9)
	assert_int(int(table["msaa"])).is_equal(2)
	assert_bool(bool(table["vrs_xr"])).is_true()
	assert_int(int(table["shadow_size"])).is_equal(2048)
	# T-318: 1 000 m in place of 200 m, since a far tree is two triangles.
	assert_float(float(table["vegetation_far_m"])).is_equal_approx(1000.0, 0.0)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])


## Acceptance 7: from each desktop look to VR and back, every property a look owns is restored, the viewport's and the renderer's
## values that only VR sets included (the user's MSAA and TAA, glow and fog, the shadow atlas and its filter).
func test_switching_to_vr_and_back_restores_every_owned_property() -> void:
	for look: StringName in [ViewState.ENGINEERING, ViewState.PRESENTATION]:
		var parts := _scene()
		var viewport: SubViewport = parts[2]
		viewport.msaa_3d = Viewport.MSAA_4X
		viewport.use_taa = true
		viewport.scaling_3d_scale = 0.8
		# Each look is entered from engineering, as in the T-234 round trip: presentation does not set the background colour, which its sky
		# leaves unused, so it keeps the one it found.
		ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
		ViewLook.apply(look, parts[0], parts[1], parts[2])
		(parts[0].environment as Environment).glow_enabled = true
		var before := ViewLook.snapshot(parts[0], parts[1], parts[2])
		ViewLook.apply(ViewState.VR, parts[0], parts[1], parts[2])
		var shown := ViewLook.snapshot(parts[0], parts[1], parts[2])
		ViewLook.apply(look, parts[0], parts[1], parts[2])
		var after := ViewLook.snapshot(parts[0], parts[1], parts[2])
		for key in ViewLook.owned_keys():
			assert_that(after[key]).override_failure_message("%s not restored after %s" % [key, look]).is_equal(before[key])
		assert_that(shown["msaa"]).is_equal(Viewport.MSAA_2X)
		assert_bool(shown["taa"]).is_false()
		assert_bool(shown["glow"]).is_false()
		assert_that(shown["vrs_mode"]).is_equal(Viewport.VRS_XR)
		assert_that(shown["vrs_update_mode"]).is_equal(Viewport.VRS_UPDATE_ALWAYS)
		assert_int(int(shown["shadow_size"])).is_equal(2048)
	var reset := _scene()
	ViewLook.apply(ViewState.ENGINEERING, reset[0], reset[1], reset[2])


## T-325: the headset's shading rates are taken anew in every frame, at the second entry as at the first, and whatever switched the shading
## off and on between. Taken once, as the engine's own default does, every entry but the first is black.
func test_every_entry_takes_the_headsets_shading_rates_anew() -> void:
	var parts := _scene()
	var viewport: SubViewport = parts[2]
	for entry in 3:
		ViewLook.apply(ViewState.VR, parts[0], parts[1], parts[2])
		assert_that(viewport.vrs_mode).is_equal(Viewport.VRS_XR)
		assert_that(viewport.vrs_update_mode).override_failure_message("entry %d" % (entry + 1)).is_equal(Viewport.VRS_UPDATE_ALWAYS)
		viewport.vrs_update_mode = Viewport.VRS_UPDATE_DISABLED
		ViewLook.apply(ViewState.VR, parts[0], parts[1], parts[2])
		assert_that(viewport.vrs_update_mode).is_equal(Viewport.VRS_UPDATE_ALWAYS)
		ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
		assert_that(viewport.vrs_mode).is_equal(Viewport.VRS_DISABLED)
		assert_that(viewport.vrs_update_mode).is_equal(Viewport.VRS_UPDATE_ONCE)


func test_the_desktop_looks_leave_the_vr_only_values_alone() -> void:
	var parts := _scene()
	var viewport: SubViewport = parts[2]
	viewport.msaa_3d = Viewport.MSAA_8X
	var atlas := ViewLook.shadow_size()
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])
	assert_that(viewport.msaa_3d).is_equal(Viewport.MSAA_8X)
	assert_that(viewport.vrs_mode).is_equal(Viewport.VRS_DISABLED)
	assert_int(ViewLook.shadow_size()).is_equal(atlas)
	assert_float(ViewLook.context_lod_scale()).is_equal_approx(1.0, 0.0)
	ViewLook.apply(ViewState.PRESENTATION, parts[0], parts[1], parts[2])
	assert_float(ViewLook.context_lod_scale()).is_equal_approx(ViewLook.PRESENTATION_LOD_SCALE, 0.0)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], parts[2])


## A tree cell of the context at the trees' range.
func _tree_cell() -> MultiMeshInstance3D:
	var cell := MultiMeshInstance3D.new()
	ContextTile.apply_range(cell, ContextMaterials.RANGE_TREES_M)
	return cell


## The VR look draws the trees no farther than its table's distance, a cell added while in VR included, and leaving gives each its own
## range back. Other multimeshes keep theirs.
func test_the_vr_look_draws_the_trees_to_its_distance_and_leaving_restores_them() -> void:
	var parts := _scene()
	var viewport: SubViewport = parts[2]
	add_child(viewport)
	var tile := Node3D.new()
	viewport.add_child(tile)
	var cell := _tree_cell()
	tile.add_child(cell)
	var other := MultiMeshInstance3D.new()
	ContextTile.apply_range(other, 600.0)
	tile.add_child(other)
	ViewLook.apply(ViewState.VR, parts[0], parts[1], viewport)
	assert_float(cell.visibility_range_end).is_equal_approx(1000.0, 1e-6)
	assert_float(cell.visibility_range_end_margin).is_equal_approx(1000.0 * ContextMaterials.RANGE_MARGIN, 1e-6)
	assert_float(other.visibility_range_end).is_equal_approx(600.0, 1e-6)
	var later := _tree_cell()
	tile.add_child(later)
	assert_float(later.visibility_range_end).is_equal_approx(1000.0, 1e-6)
	ViewLook.apply(ViewState.ENGINEERING, parts[0], parts[1], viewport)
	for node: MultiMeshInstance3D in [cell, later]:
		assert_float(node.visibility_range_end).is_equal_approx(ContextMaterials.RANGE_TREES_M, 1e-6)
		assert_bool(node.has_meta(ViewLook.VEGETATION_META)).is_false()
	var after := _tree_cell()
	tile.add_child(after)
	assert_float(after.visibility_range_end).is_equal_approx(ContextMaterials.RANGE_TREES_M, 1e-6)
	remove_child(viewport)

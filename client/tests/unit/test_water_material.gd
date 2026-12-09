extends GdUnitTestSuite
## WaterMaterial unit tests (T-155, Part B): the water and watercourse materials, their shader (no screen or depth read, no culling, a
## scrolling normal), the darker watercourse, and the view state the water shares with the context surfaces. No backend.


func after_test() -> void:
	WaterMaterial.use_coverage(false)


func _code_of(key: String) -> String:
	return (WaterMaterial.for_key(key) as ShaderMaterial).shader.code


func test_the_water_keys_have_materials_and_no_other_key_does() -> void:
	assert_object(WaterMaterial.for_key(WaterMaterial.WATER)).is_not_null()
	assert_object(WaterMaterial.for_key(WaterMaterial.WATERCOURSE)).is_not_null()
	assert_object(WaterMaterial.for_key("building_wall")).is_null()


func test_the_water_shader_reads_no_screen_or_depth_texture_in_godot_3_or_4_form() -> void:
	var code := _code_of(WaterMaterial.WATER)
	assert_bool(code.contains("SCREEN_TEXTURE")).is_false()
	assert_bool(code.contains("DEPTH_TEXTURE")).is_false()
	assert_bool(code.contains("hint_screen_texture")).is_false()
	assert_bool(code.contains("hint_depth_texture")).is_false()


func test_the_water_keeps_godot_default_back_face_culling() -> void:
	var code := _code_of(WaterMaterial.WATER)
	assert_bool(code.contains("cull_disabled")).is_false()
	assert_bool(code.contains("render_mode depth_draw_always;")).is_true()


func test_the_water_is_opaque_its_alpha_is_the_x_ray_zone_alone() -> void:
	var code := WaterMaterial.SHADER_CODE
	assert_bool(code.contains("\n\tALPHA = alpha;\n")).is_true()
	# The only factor on alpha is the diagnostics dimming: no other scale of the water's alpha.
	assert_int(code.count("alpha *= ")).is_equal(1)
	assert_bool(code.contains("transparent")).is_false()


func test_the_water_normal_moves_with_time() -> void:
	assert_bool(WaterMaterial.SHADER_CODE.contains("TIME * wave_speed")).is_true()
	assert_bool(WaterMaterial.SHADER_CODE.contains("texture(wave_normal, uv)")).is_true()


func test_a_selected_water_object_is_tinted_by_the_index_in_uv2() -> void:
	var code := WaterMaterial.SHADER_CODE
	assert_bool(code.contains("instance uniform int selected_object = -1;")).is_true()
	assert_bool(code.contains("abs(UV2.x - float(selected_object)) < 0.5")).is_true()
	var material := WaterMaterial.for_key(WaterMaterial.WATER) as ShaderMaterial
	assert_bool(material.get_shader_parameter("select_colour") == ContextMaterials.SELECT_COLOUR).is_true()


func test_the_water_scrolls_a_normal_map_read_from_a_noise_texture() -> void:
	var material := WaterMaterial.for_key(WaterMaterial.WATER) as ShaderMaterial
	assert_bool(material.shader.code.contains("hint_normal")).is_true()
	assert_bool(material.shader.code.contains("TIME")).is_true()
	assert_object(material.get_shader_parameter("wave_normal")).is_instanceof(NoiseTexture2D)


func test_the_watercourse_is_a_little_darker_than_the_water() -> void:
	var lake: Color = (WaterMaterial.for_key(WaterMaterial.WATER) as ShaderMaterial).get_shader_parameter("albedo_colour")
	var river: Color = (WaterMaterial.for_key(WaterMaterial.WATERCOURSE) as ShaderMaterial).get_shader_parameter("albedo_colour")
	assert_float(river.get_luminance()).is_less(lake.get_luminance())


func test_the_water_shares_the_context_view_state_and_takes_the_alpha_hash() -> void:
	var code := _code_of(WaterMaterial.WATER)
	assert_bool(code.contains("xray_zone(world)")).is_true()
	assert_bool(code.contains("diagnostics_on")).is_true()
	assert_bool(code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
	assert_bool(code.contains("blend_")).is_false()


func test_the_water_shader_takes_the_alpha_to_coverage_flavour_under_msaa() -> void:
	assert_bool(WaterMaterial.shader_code(true) != WaterMaterial.shader_code(false)).is_true()
	assert_bool(WaterMaterial.shader_code(true).contains("alpha_to_coverage")).is_true()
	assert_bool(WaterMaterial.shader_code(false).contains("alpha_to_coverage")).is_false()

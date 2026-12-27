extends GdUnitTestSuite
## The cut of the model at the table's edge (T-340): the shaders' variants, what is hidden, the pointer's span, and that all comes back.

var _world: Node3D
var _cut: XrTableCut


func before_test() -> void:
	_world = Node3D.new()
	add_child(_world)
	Origin.bind_world(_world)
	_cut = XrTableCut.new()
	_cut.place(Vector3(0.0, 0.9, 0.0), Vector2(1.0, 0.0), Vector2(0.6, 0.4), 100.0)


func after_test() -> void:
	_cut.end()
	Origin.bind_world(null)
	_world.free()


func _placed(at: Vector3, material: Material) -> MeshInstance3D:
	var owner := Node3D.new()
	_world.add_child(owner)
	Origin.place(owner, PackedFloat64Array([at.x, at.y, at.z]))
	var drawn := MeshInstance3D.new()
	drawn.mesh = BoxMesh.new()
	(drawn.mesh as BoxMesh).material = material
	owner.add_child(drawn)
	return drawn


static func _shader_files(folder: String) -> PackedStringArray:
	var out := PackedStringArray()
	for file in DirAccess.get_files_at(folder):
		if file.get_extension() == "gdshader":
			out.append(folder.path_join(file))
	for inner in DirAccess.get_directories_at(folder):
		out.append_array(_shader_files(folder.path_join(inner)))
	return out


static func _params(shader: Shader) -> Array:
	return shader.get_shader_uniform_list().map(func(one: Dictionary) -> String: return one["name"])


## Acceptance 3: each spatial shader of the repository has a variant that tests the place of a pixel first and keeps all its parameters.
func test_every_spatial_shader_has_a_variant() -> void:
	var count := 0
	for path in _shader_files("res://addons"):
		var shader := load(path) as Shader
		if shader.get_mode() != Shader.MODE_SPATIAL:
			continue
		count += 1
		var made := XrTableCutShaders.variant_of(shader)
		assert_object(XrTableCutShaders.variant_of(shader)).is_same(made)
		assert_int(made.code.count("if (coypu_inside <")).append_failure_message(path).is_equal(1)
		assert_array(_params(made)).append_failure_message(path).is_equal(_params(shader))
		assert_int(made.code.count("{")).append_failure_message(path).is_equal(made.code.count("}"))
	assert_int(count).is_greater(8)
	for own in _written_shaders("res://addons"):
		var made := XrTableCutShaders.variant_of(own)
		assert_int(made.code.count("if (coypu_inside <")).append_failure_message(own.code.left(200)).is_equal(1)
		assert_array(_params(made)).append_failure_message(own.code.left(200)).is_equal(_params(own))


## The spatial shaders that scripts keep as a text of their own: each constant, or list of them, that starts as one.
static func _written_shaders(folder: String) -> Array[Shader]:
	var out: Array[Shader] = []
	for file in DirAccess.get_files_at(folder):
		if file.get_extension() != "gd":
			continue
		var path := folder.path_join(file)
		if not FileAccess.get_file_as_string(path).contains("shader_type spatial;") or file.begins_with("table_cut"):
			continue
		for text: Variant in (load(path) as GDScript).get_script_constant_map().values():
			# A template with marks to fill in is no shader yet.
			if text is String and not RegEx.create_from_string("%s|\\{\\w+\\}").search(text) and (text as String).strip_edges().begins_with("shader_type spatial;") and (text as String).contains("void fragment()"):
				var shader := Shader.new()
				shader.code = FoliageModels.code_of(false) if (text as String).contains("JITTER") else text as String
				out.append(shader)
	for inner in DirAccess.get_directories_at(folder):
		out.append_array(_written_shaders(folder.path_join(inner)))
	return out


func test_a_nested_fragment_and_a_missing_one_are_cut() -> void:
	var nested := XrTableCutShaders.with_cut("shader_type spatial;\nvoid fragment() {\n	if (true) { ALBEDO = vec3(1.0); }\n}\nvoid light() {\n}\n")
	assert_int(nested.find("discard;")).append_failure_message("the pixel is dropped after the textures are read").is_greater(nested.find("ALBEDO"))
	var early := XrTableCutShaders.with_cut("shader_type spatial;\nvoid fragment() {\n	if (UV.x > 0.5) { return; }\n	ALBEDO = vec3(1.0);\n}\n")
	assert_int(early.find("discard;")).append_failure_message("a fragment() that can end early is cut first").is_less(early.find("return;"))
	assert_bool(nested.ends_with("void light() {\n}\n")).is_true()
	assert_bool(XrTableCutShaders.with_cut("shader_type spatial;\n").contains("discard;")).is_true()
	var soft := XrTableCutShaders.with_cut("shader_type spatial;\nrender_mode alpha_to_coverage;\nvoid fragment() {\n	ALPHA = 0.5;\n}\n")
	assert_int(soft.find("ALPHA *=")).is_greater(soft.find("ALPHA = 0.5"))


func test_a_standard_material_has_a_twin_with_its_values() -> void:
	var source := StandardMaterial3D.new()
	source.albedo_color = Color(0.2, 0.4, 0.6, 0.5)
	source.roughness = 0.3
	source.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	source.cull_mode = BaseMaterial3D.CULL_DISABLED
	var twin := XrTableCutShaders.standard(source)
	assert_that(twin.get_shader_parameter(&"albedo")).is_equal(source.albedo_color)
	assert_bool(twin.shader.code.contains("ALPHA = colour.a;")).is_true()
	assert_bool(twin.shader.code.contains("cull_disabled")).is_true()
	assert_object(XrTableCutShaders.standard(source).shader).append_failure_message("like materials share a shader").is_same(twin.shader)
	source.roughness = 0.8
	XrTableCutShaders.copy_values(source, twin)
	assert_float(twin.get_shader_parameter(&"roughness")).is_equal_approx(0.8, 1e-6)


## What is off the table is hidden in the renderer alone (its layers), so the cut's own record is asked.
func _off(drawn: Node3D) -> bool:
	return _cut.is_off(drawn)


## Acceptance 5: what lies wholly off the table is not drawn, what crosses its edge is, and all is back at the end; the nodes' own
## properties are never touched.
func test_things_off_the_table_are_not_drawn_and_come_back() -> void:
	var material := StandardMaterial3D.new()
	var on := _placed(Vector3(0.0, 0.9, 0.0), material)
	var crossing := _placed(Vector3(0.9, 0.9, 0.0), material)
	var off := _placed(Vector3(5.0, 0.9, 0.0), material)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.1)
	assert_bool(_off(on)).is_false()
	assert_bool(_off(crossing)).is_false()
	assert_bool(_off(off)).is_true()
	assert_int(_cut.hidden_count()).is_equal(1)
	assert_bool(off.is_visible_in_tree()).append_failure_message("the node's own visibility is its owner's").is_true()
	var late := _placed(Vector3(0.0, 0.9, 4.0), material)
	_cut.update(0.1)
	assert_bool(_off(late)).append_failure_message("what streams in later is cut too").is_true()
	_cut.place(Vector3(5.0, 0.9, 0.0), Vector2(1.0, 0.0), Vector2(0.6, 0.4), 100.0)
	_cut.update(0.1)
	assert_bool(_off(off)).is_false()
	assert_bool(_off(on)).is_true()
	assert_object(on.mesh.surface_get_material(0)).is_same(material)
	assert_object(on.get_surface_override_material(0)).is_null()
	_cut.end()
	assert_int(_cut.hidden_count()).is_equal(0)
	assert_bool(_cut.is_active()).is_false()


## A layer switched off while its things are off the table stays off when they come back over it, and when the cut ends.
func test_what_its_owner_hides_meanwhile_stays_hidden() -> void:
	var marker := _placed(Vector3(5.0, 0.9, 0.0), StandardMaterial3D.new())
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.1)
	marker.get_parent().visible = false
	_cut.place(Vector3(5.0, 0.9, 0.0), Vector2(1.0, 0.0), Vector2(0.6, 0.4), 100.0)
	_cut.update(0.1)
	assert_bool(marker.is_visible_in_tree()).is_false()
	_cut.end()
	assert_bool(marker.is_visible_in_tree()).is_false()


## A thing whose mesh comes later is not judged before, and a thing that moves by itself is followed.
func test_late_meshes_and_moving_things_are_followed() -> void:
	var late := _placed(Vector3(2.0, 0.9, 0.0), null)
	var box := late.mesh
	late.mesh = null
	var car := _placed(Vector3(0.0, 0.9, 0.0), StandardMaterial3D.new())
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.01)
	assert_bool(_off(late)).append_failure_message("its size is not known yet").is_false()
	(box as BoxMesh).size = Vector3(0.2, 0.2, 0.2)
	late.mesh = box
	_cut.update(0.01)
	_cut.update(0.01)
	assert_bool(_off(late)).is_true()
	(late.mesh as BoxMesh).size = Vector3(4.0, 0.2, 0.2)
	for frame in 70:
		(car.get_parent() as Node3D).position.x += 0.1
		_cut.update(0.01)
	assert_bool(_off(late)).append_failure_message("it grew over the edge").is_false()
	assert_bool(_off(car)).append_failure_message("it drove off the table").is_true()


func test_a_text_shows_whole_or_not_at_all() -> void:
	var label := Label3D.new()
	_world.add_child(label)
	label.position = Vector3(0.61, 1.0, 0.0)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.1)
	assert_bool(_off(label)).is_true()
	assert_int(label.layers).append_failure_message("the text's own layers are its owner's").is_equal(1)
	label.position.x = 0.59
	_cut.update(0.1)
	assert_bool(_off(label)).is_false()


## Acceptance 4's maths: where a ray is over the table, for a turned table and the circle of the drawing distance.
func test_the_pointers_span_over_the_table() -> void:
	var down := _cut.span_of(Vector3(0.0, 1.9, 0.0), Vector3.DOWN)
	assert_float(down.x).is_equal(0.0)
	assert_bool(is_inf(down.y) or down.y > 10.0).is_true()
	assert_that(_cut.span_of(Vector3(0.7, 1.9, 0.0), Vector3.DOWN)).is_equal(Vector2.ZERO)
	var level := _cut.span_of(Vector3(-2.0, 1.0, 0.1), Vector3.RIGHT)
	assert_vector(level).is_equal_approx(Vector2(1.4, 2.6), Vector2.ONE * 1e-5)
	assert_that(_cut.span_of(Vector3(-2.0, 1.0, 0.5), Vector3.RIGHT)).is_equal(Vector2.ZERO)
	var behind := _cut.span_of(Vector3(2.0, 1.0, 0.0), Vector3.RIGHT)
	assert_bool(behind.y <= behind.x).is_true()
	var way := Vector2.from_angle(PI / 2.0)
	_cut.place(Vector3.ZERO, way, Vector2(0.6, 0.4), 100.0)
	assert_vector(_cut.span_of(Vector3(-2.0, 0.0, 0.0), Vector3.RIGHT)).is_equal_approx(Vector2(1.6, 2.4), Vector2.ONE * 1e-5)
	_cut.place(Vector3.ZERO, Vector2(1.0, 0.0), Vector2.ONE * XrTableCutShaders.NO_EDGE_M, 0.3)
	assert_vector(_cut.span_of(Vector3(-2.0, 0.0, 0.0), Vector3.RIGHT)).is_equal_approx(Vector2(1.7, 2.3), Vector2.ONE * 1e-4)
	assert_float(_cut.inside(Vector3(0.0, 7.0, 0.2))).is_equal_approx(0.1, 1e-5)

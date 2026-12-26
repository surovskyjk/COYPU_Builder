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


func test_a_nested_fragment_and_a_missing_one_are_cut() -> void:
	var nested := XrTableCutShaders.with_cut("shader_type spatial;\nvoid fragment() {\n	if (true) { ALBEDO = vec3(1.0); }\n}\nvoid light() {\n}\n")
	assert_int(nested.find("discard;")).is_less(nested.find("ALBEDO"))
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


## Acceptance 5: what lies wholly off the table hides, what crosses its edge shows, and all is back at the end, the nodes' own materials too.
func test_things_off_the_table_hide_and_come_back() -> void:
	var material := StandardMaterial3D.new()
	var on := _placed(Vector3(0.0, 0.9, 0.0), material)
	var crossing := _placed(Vector3(0.9, 0.9, 0.0), material)
	var off := _placed(Vector3(5.0, 0.9, 0.0), material)
	var hidden_by_owner := _placed(Vector3(0.1, 0.9, 0.0), material)
	hidden_by_owner.get_parent().visible = false
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.1)
	assert_bool(on.is_visible_in_tree()).is_true()
	assert_bool(crossing.is_visible_in_tree()).is_true()
	assert_bool(off.is_visible_in_tree()).is_false()
	assert_int(_cut.hidden_count()).is_equal(1)
	var late := _placed(Vector3(0.0, 0.9, 4.0), material)
	_cut.update(0.1)
	assert_bool(late.is_visible_in_tree()).append_failure_message("what streams in later is cut too").is_false()
	_cut.place(Vector3(5.0, 0.9, 0.0), Vector2(1.0, 0.0), Vector2(0.6, 0.4), 100.0)
	_cut.update(0.1)
	assert_bool(off.is_visible_in_tree()).is_true()
	assert_bool(on.is_visible_in_tree()).is_false()
	assert_object(on.mesh.surface_get_material(0)).is_same(material)
	assert_object(on.get_surface_override_material(0)).is_null()
	_cut.end()
	for drawn: MeshInstance3D in [on, crossing, off, late]:
		assert_bool(drawn.is_visible_in_tree()).is_true()
	assert_bool(hidden_by_owner.is_visible_in_tree()).is_false()
	assert_bool(_cut.is_active()).is_false()


func test_a_text_shows_whole_or_not_at_all() -> void:
	var label := Label3D.new()
	_world.add_child(label)
	label.position = Vector3(0.61, 1.0, 0.0)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.1)
	assert_int(label.layers).is_equal(0)
	label.position.x = 0.59
	_cut.update(0.1)
	assert_int(label.layers).is_equal(1)
	label.position.x = 3.0
	_cut.update(0.1)
	_cut.end()
	assert_int(label.layers).is_equal(1)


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

extends GdUnitTestSuite
## The cut of the model at the table's edge (T-340): the shaders' variants, what is hidden, the pointer's span, and that all comes back.

var _world: Node3D
var _cut: XrTableCut
var _seen: Recorder


## The rendering server with a memory: the last of each thing the cut gave it, which the server itself does not tell.
class Recorder:
	extends RefCounted
	var calls := 0
	var masks := {}  # instance -> its layers
	var overrides := {}  # instance -> its material override
	var surfaces := {}  # [instance, surface] -> its material
	var meshes := {}  # multimesh -> its mesh
	var mesh_surfaces := {}  # [mesh, surface] -> its material
	var shaders := {}  # material -> its shader

	func instance_set_layer_mask(instance: RID, mask: int) -> void:
		calls += 1
		masks[instance] = mask
		RenderingServer.instance_set_layer_mask(instance, mask)

	func instance_geometry_set_material_override(instance: RID, material: RID) -> void:
		calls += 1
		overrides[instance] = material
		RenderingServer.instance_geometry_set_material_override(instance, material)

	func instance_geometry_set_material_overlay(instance: RID, material: RID) -> void:
		calls += 1
		RenderingServer.instance_geometry_set_material_overlay(instance, material)

	func instance_set_surface_override_material(instance: RID, surface: int, material: RID) -> void:
		calls += 1
		surfaces[[instance, surface]] = material
		RenderingServer.instance_set_surface_override_material(instance, surface, material)

	func multimesh_set_mesh(multimesh: RID, mesh: RID) -> void:
		calls += 1
		meshes[multimesh] = mesh
		RenderingServer.multimesh_set_mesh(multimesh, mesh)

	func mesh_surface_set_material(mesh: RID, surface: int, material: RID) -> void:
		calls += 1
		mesh_surfaces[[mesh, surface]] = material
		RenderingServer.mesh_surface_set_material(mesh, surface, material)

	func material_set_shader(material: RID, shader: RID) -> void:
		calls += 1
		shaders[material] = shader
		RenderingServer.material_set_shader(material, shader)


func before_test() -> void:
	_world = Node3D.new()
	add_child(_world)
	Origin.bind_world(_world)
	_seen = Recorder.new()
	_cut = XrTableCut.new(_seen)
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


## F-T340-1: a tile dragged wholly off the table and partly back shows only the names that stand on it. What the renderer was given
## counts, since the cut's own record once said otherwise.
func test_a_text_off_the_table_stays_off_when_its_tile_comes_back() -> void:
	var drawn := _placed(Vector3(0.0, 0.9, 0.0), StandardMaterial3D.new())
	(drawn.mesh as BoxMesh).size = Vector3.ONE * 0.2
	var names: Array[Label3D] = []
	for x: float in [0.0, 0.5]:
		var label := Label3D.new()
		drawn.get_parent().add_child(label)
		label.position.x = x
		names.append(label)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	for step: Array in [[0.0, 1, 1], [0.3, 1, 0], [5.0, 0, 0], [0.3, 1, 0], [0.0, 1, 1], [5.0, 0, 0], [0.3, 1, 0]]:
		_world.position.x = step[0]
		_cut.update(0.01)
		for index in 2:
			assert_int(_seen.masks.get(names[index].get_instance(), 1)).append_failure_message("name %d with the model at %.1f" % [index, step[0]]).is_equal(step[1 + index])
			assert_bool(_off(names[index])).is_equal(step[1 + index] == 0)
	_cut.end()
	for label in names:
		assert_int(_seen.masks[label.get_instance()]).is_equal(1)


func _mesh_of_two(first: Material, second: Material) -> ArrayMesh:
	var mesh := ArrayMesh.new()
	for material: Material in [first, second]:
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, BoxMesh.new().get_mesh_arrays())
		mesh.surface_set_material(mesh.get_surface_count() - 1, material)
	return mesh


func _many(mesh: Mesh) -> MultiMeshInstance3D:
	var node := MultiMeshInstance3D.new()
	node.multimesh = MultiMesh.new()
	node.multimesh.transform_format = MultiMesh.TRANSFORM_3D
	node.multimesh.mesh = mesh
	node.multimesh.instance_count = 2
	_world.add_child(node)
	Origin.place(node, PackedFloat64Array([0.0, 0.9, 0.0]))
	return node


static func _shader_material() -> ShaderMaterial:
	var made := ShaderMaterial.new()
	made.shader = Shader.new()
	made.shader.code = "shader_type spatial;\nuniform vec4 tint;\nvoid fragment() {\n	ALBEDO = tint.rgb;\n}\n"
	made.set_shader_parameter(&"tint", Color.RED)
	return made


## F594: the library's thumbnails draw the very meshes and materials the placed objects have, in a world of their own. The cut gives the
## renderer nothing about either: only instances, multimeshes and copies of its own.
func test_the_cut_touches_no_mesh_or_material_that_is_drawn_elsewhere() -> void:
	var plain := StandardMaterial3D.new()
	var shaded := _shader_material()
	var two := _mesh_of_two(plain, shaded)
	var one := BoxMesh.new()
	one.material = shaded
	var nodes: Array[MultiMeshInstance3D] = [_many(two), _many(two), _many(one)]
	var single := _placed(Vector3(0.0, 0.9, 0.0), shaded)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	for frame in 80:
		_cut.update(0.01)
	for mesh: Mesh in [two, one, single.mesh]:
		for surface in mesh.get_surface_count():
			assert_bool(_seen.mesh_surfaces.has([mesh.get_rid(), surface])).append_failure_message("a shared mesh was given a material").is_false()
	for material: Material in [plain, shaded]:
		assert_bool(_seen.shaders.has(material.get_rid())).append_failure_message("a shared material was given a shader").is_false()
	# Yet each is drawn with the cut.
	var copy: RID = _seen.meshes[nodes[0].multimesh.get_rid()]
	assert_bool(copy == two.get_rid()).is_false()
	assert_bool(_seen.meshes[nodes[1].multimesh.get_rid()] == copy).append_failure_message("one copy for all that share the mesh").is_true()
	for surface in 2:
		assert_bool((_seen.mesh_surfaces[[copy, surface]] as RID).is_valid()).is_true()
	assert_bool(_seen.overrides[nodes[2].get_instance()] in [shaded.get_rid(), RID()]).is_false()
	assert_bool(_seen.surfaces[[single.get_instance(), 0]] in [shaded.get_rid(), RID()]).is_false()
	_cut.end()
	assert_bool(_seen.meshes[nodes[0].multimesh.get_rid()] == two.get_rid()).is_true()
	assert_bool(_seen.meshes[nodes[1].multimesh.get_rid()] == two.get_rid()).is_true()
	assert_bool(_seen.overrides[nodes[2].get_instance()] == RID()).is_true()
	assert_bool(_seen.surfaces[[single.get_instance(), 0]] == RID()).is_true()


## A twin of a [ShaderMaterial] draws the values its material has: at once after a change of the view, else within a pass of the sweep.
func test_a_twin_follows_its_material() -> void:
	var source := _shader_material()
	_placed(Vector3(0.0, 0.9, 0.0), source)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.01)
	var twin := _cut._cut_material(source)
	assert_object(twin).is_not_same(source)
	assert_that(twin.get_shader_parameter(&"tint")).is_equal(Color.RED)
	source.set_shader_parameter(&"tint", Color.BLUE)
	EventBus.view_changed.emit()
	_cut.update(0.0)
	assert_that(twin.get_shader_parameter(&"tint")).is_equal(Color.BLUE)
	source.set_shader_parameter(&"tint", null)
	for frame in 60:
		_cut.update(0.01)
	assert_that(twin.get_shader_parameter(&"tint")).is_null()
	source.shader = Shader.new()
	source.shader.code = "shader_type spatial;\nuniform float other;\nvoid fragment() {\n}\n"
	source.set_shader_parameter(&"other", 2.0)
	for frame in 60:
		_cut.update(0.01)
	assert_object(twin.shader).is_same(XrTableCutShaders.variant_of(source.shader))
	assert_float(twin.get_shader_parameter(&"other")).is_equal(2.0)


## A model that stands and does not change gives the renderer nothing, and a moved one only what came on or went off the table.
func test_only_what_changed_is_sent() -> void:
	var two := _mesh_of_two(StandardMaterial3D.new(), _shader_material())
	_many(two)
	for x: float in [0.0, 0.2, 5.0]:
		_placed(Vector3(x, 0.9, 0.0), _shader_material())
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.01)
	_seen.calls = 0
	for frame in 200:
		_cut.update(0.01)
	assert_int(_seen.calls).append_failure_message("sent while nothing changed").is_equal(0)
	for frame in 50:
		_world.position.x += 0.001
		_cut.update(0.01)
	assert_int(_seen.calls).append_failure_message("sent while the model moved and nothing crossed the edge").is_equal(0)


## A part that was given another material while it lay off the table comes on with the cut, however many others are watched.
func test_a_part_changed_while_it_was_off_comes_on_cut() -> void:
	var material := StandardMaterial3D.new()
	for index in 3 * XrTableCut.WATCH_MOST:
		_placed(Vector3(0.0, 0.9, 0.0), material)
	var drawn := _placed(Vector3(1.7, 0.9, 0.0), material)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	_cut.update(0.001)
	assert_bool(_off(drawn)).is_true()
	drawn.material_override = _shader_material()
	_world.position.x = -0.8
	_cut.update(0.001)
	assert_bool(_off(drawn)).is_false()
	assert_bool(_seen.overrides.get(drawn.get_instance(), RID()) in [RID(), drawn.material_override.get_rid()]).is_false()


## A large scene is taken up over many frames: nothing of it shows until all has its cut, then what is on the table, a few shaders a frame.
func test_a_spread_opening_shows_nothing_before_all_is_cut() -> void:
	var drawn: Array[MeshInstance3D] = []
	for index in 60:
		drawn.append(_placed(Vector3(0.05 * index, 0.9, 0.0), StandardMaterial3D.new() if index % 2 == 0 else _shader_material()))
	_cut.step_usec = 1
	_cut.begin(_world, [_world] as Array[Node3D], null)
	var frames := 0
	var late: MeshInstance3D
	while _cut.is_opening() and frames < 500:
		_cut.update(0.01)
		frames += 1
		if frames == 5:
			late = _placed(Vector3(0.1, 0.9, 0.0), StandardMaterial3D.new())
			drawn.append(late)
		for one in drawn:
			if int(_seen.masks.get(one.get_instance(), 0)) != 0:
				assert_object(_cut._given.get(one.get_instance_id())).append_failure_message("shown without its cut").is_not_null()
				assert_array(_cut._uncut).append_failure_message("shown before all has its cut").is_empty()
	assert_int(frames).is_between(10, 499)
	for one in drawn:
		var east := one.global_position.x
		if east < 0.6 or east > 1.6:  # between them the circle round the box still reaches the table
			assert_bool(int(_seen.masks[one.get_instance()]) != 0).append_failure_message(str(east)).is_equal(east < 0.6)
		assert_bool(_seen.overrides.get(one.get_instance(), RID()) == RID() and _seen.surfaces.get([one.get_instance(), 0], RID()) == RID()).is_false()


## Parts that keep coming, as tiles do while they load, do not hold the opening for ever.
func test_the_opening_ends_though_parts_keep_coming() -> void:
	for index in 60:
		_placed(Vector3(0.0, 0.9, 0.0), _shader_material())
	_cut.step_usec = 1
	_cut.begin(_world, [_world] as Array[Node3D], null)
	var frames := 0
	while _cut.is_opening() and frames < 500:
		if _cut._shown_in > 0:
			_placed(Vector3(0.1, 0.9, 0.0), _shader_material())
		_cut.update(0.01)
		frames += 1
	assert_int(frames).is_between(XrTableCut.SHOW_MOST, 499)
	assert_int(_cut.hidden_count()).is_equal(0)
	assert_bool(_seen.masks.values().has(0)).append_failure_message("all that came shows").is_false()


## A node that leaves the scene while it waits to be measured, as a tile does that a finer one replaces, is passed over; back again, it is
## measured and cut like the rest.
func test_a_node_may_leave_the_scene_while_the_table_opens() -> void:
	var owner := _placed(Vector3(0.0, 0.9, 0.0), _shader_material()).get_parent() as Node3D
	_cut.step_usec = 1
	_cut.begin(_world, [_world] as Array[Node3D], null)
	await assert_error(func() -> void:
		_cut._take_up(1)
		while _cut._unsized.is_empty():
			_cut._take_up(1)
		_world.remove_child(owner)
		while _cut.is_opening():
			_cut.update(0.01)).is_success()
	_world.add_child(owner)
	for frame in 3:
		_cut.update(0.01)
	assert_int(_cut.hidden_count()).is_equal(0)
	Origin.place(owner, PackedFloat64Array([50.0, 0.9, 0.0]))
	for frame in XrTableCut.STILL_FRAMES:
		_cut.update(0.01)
	assert_int(_cut.hidden_count()).append_failure_message("it has a size, so it is hidden off the table").is_equal(1)


## Left before it has opened, the table gives all back, at any frame.
func test_an_end_in_the_middle_of_the_opening_gives_all_back() -> void:
	var drawn: Array[MeshInstance3D] = []
	for index in 40:
		drawn.append(_placed(Vector3(0.05 * index, 0.9, 0.0), _shader_material()))
	var label := Label3D.new()
	drawn[0].add_child(label)
	_cut.step_usec = 1
	for frames: int in [1, 4, 9, 14, 17, 18, 19, 20, 25]:
		_cut.begin(_world, [_world] as Array[Node3D], null)
		for frame in frames:
			_cut.update(0.01)
		_cut.end()
		assert_bool(_cut.is_opening()).is_false()
		for one: GeometryInstance3D in drawn + [label]:
			assert_int(int(_seen.masks.get(one.get_instance(), 1))).append_failure_message("after %d frames" % frames).is_not_equal(0)
		for one in drawn:
			assert_bool(_seen.overrides.get(one.get_instance(), RID()) == RID() and _seen.surfaces.get([one.get_instance(), 0], RID()) == RID()).is_true()


## The shaders are made before the table opens, one at a time with a rest between, for the world and the layers beside it, not for the rig.
func test_the_warmup_makes_the_shaders_ahead() -> void:
	var skip := Node3D.new()
	_world.add_child(skip)
	var none := MeshInstance3D.new()
	none.mesh = BoxMesh.new()
	none.material_override = _shader_material()
	skip.add_child(none)
	var materials: Array[ShaderMaterial] = []
	for index in 3:
		var material := _shader_material()
		var shader := Shader.new()
		shader.code = material.shader.code + "\n// %d\n" % index
		material.shader = shader
		materials.append(material)
		_placed(Vector3(float(index), 0.0, 0.0), material)
	var made := func() -> int: return materials.filter(func(one: ShaderMaterial) -> bool: return XrTableCutShaders._variants.has(one.shader.get_instance_id())).size()
	var warmup := XrTableCutWarmup.new()
	var last := 0
	var last_at := -XrTableCutWarmup.SHADER_REST
	for frame in 200:
		warmup.step(_world, skip)
		var now: int = made.call()
		if now != last:
			assert_int(now).is_equal(last + 1)
			assert_int(frame - last_at).is_greater_equal(XrTableCutWarmup.SHADER_REST)
			last = now
			last_at = frame
	assert_int(last).is_equal(3)
	assert_bool(XrTableCutShaders._variants.has((none.material_override as ShaderMaterial).shader.get_instance_id())).is_false()


## An owner that sets the material it had set before puts it in the twin's place in the renderer, which shows nowhere on the node: after
## a change of the look or the layers all is given again. A mesh built again in place is given its twins in the next frame.
func test_what_owners_set_again_is_cut_again() -> void:
	var material := StandardMaterial3D.new()
	var drawn := _placed(Vector3(0.0, 0.9, 0.0), null)
	drawn.material_override = material
	var built := _placed(Vector3(0.0, 0.9, 0.0), null)
	built.mesh = _mesh_of_two(material, material)
	_cut.begin(_world, [_world] as Array[Node3D], null)
	for frame in 60:
		_cut.update(0.01)
	var twin: RID = _seen.overrides[drawn.get_instance()]
	drawn.material_override = material
	_seen.overrides.clear()
	EventBus.layers_changed.emit()
	for frame in 60:
		_cut.update(0.01)
	assert_bool(_seen.overrides.get(drawn.get_instance()) == twin).is_true()
	_seen.surfaces.clear()
	(built.mesh as ArrayMesh).clear_surfaces()
	(built.mesh as ArrayMesh).add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, BoxMesh.new().get_mesh_arrays())
	(built.mesh as ArrayMesh).surface_set_material(0, material)
	_cut.update(0.0)
	assert_bool(_seen.surfaces.get([built.get_instance(), 0]) == twin).is_true()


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

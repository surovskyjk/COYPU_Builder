extends GdUnitTestSuite
## T-278 criterion 2: materials with images on what the 3D views draw. A definition stands in for a material name through one shared
## material, for both looks; the image stays on its place in the project when the render origin moves; the textures never take more than
## the budget; and without an override every surface has the material it was built with.

const SIZE_M := 0.7

var _bytes := PackedByteArray()
var _calls: Array = []
var _listed := {}


func before_test() -> void:
	var image := Image.create(64, 32, false, Image.FORMAT_RGB8)
	image.fill(Color(0.25, 0.5, 0.75))
	_bytes = image.save_png_to_buffer()
	_calls.clear()
	_listed = {"materials": [], "overrides": {}, "names": ["ballast", "concrete"], "revision": 1}


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_mode(ViewState.REALISTIC)


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


## The fake backend: the listed materials, and one image, given in two parts.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params])
	var listed := _listed
	await get_tree().process_frame
	if method == "material.image":
		var half := _bytes.size() / 2
		var part := int(params["part"])
		return _reply({"parts": 2, "part": part}, {"data": _bytes.slice(0, half) if part == 0 else _bytes.slice(half)})
	return _reply(listed)


func _item(sha: String, more: Dictionary = {}) -> Dictionary:
	var item := {
		"sha256": sha, "name": sha, "base_colour": [1.0, 1.0, 1.0], "roughness": 0.9, "metallic": 0.0, "opacity": 1.0, "glow": 0.0,
		"size_m": SIZE_M, "mapping": "world", "licence": "CC0-1.0", "source": "drawn here", "names": [], "objects": 0,
		"images": [{"role": "colour", "sha256": "image", "width": 64, "height": 32, "bytes": _bytes.size(), "media_type": "image/png"}],
	}
	item.merge(more, true)
	return item


func _use(items: Array, overrides: Dictionary) -> void:
	for item: Dictionary in items:
		item["names"] = overrides.keys().filter(func(key: String) -> bool: return overrides[key] == item["sha256"])
	_listed["materials"] = items
	_listed["overrides"] = overrides


func _materials() -> TexturedMaterials:
	var made: TexturedMaterials = auto_free(TexturedMaterials.new())
	made.setup(_fake)
	add_child(made)
	return made


func _named(resource_name: String) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.resource_name = resource_name
	return material


## A node of one triangle for each material name.
func _node(names: Array) -> MeshInstance3D:
	var mesh := ArrayMesh.new()
	for resource_name: String in names:
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.FORWARD])
		arrays[Mesh.ARRAY_NORMAL] = PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		mesh.surface_set_material(mesh.get_surface_count() - 1, _named(resource_name))
	var node: MeshInstance3D = auto_free(MeshInstance3D.new())
	node.mesh = mesh
	add_child(node)
	return node


func _parameter(node: MeshInstance3D, surface: int, parameter: String) -> Variant:
	return (node.mesh.surface_get_material(surface) as ShaderMaterial).get_shader_parameter(parameter)


# --- the override -------------------------------------------------------------------------------------------

func test_a_definition_stands_in_for_its_name_and_leaves_again() -> void:
	var node := _node(["TrackMaterial_Ballast_Placeholder", "TrackMaterial_Rail_Placeholder"])
	var before := [node.mesh.surface_get_material(0), node.mesh.surface_get_material(1)]
	var materials := _materials()
	await materials.refresh()
	assert_object(node.mesh.surface_get_material(0)).is_same(before[0])
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	assert_object(node.mesh.surface_get_material(0)).is_instanceof(ShaderMaterial)
	assert_object(node.mesh.surface_get_material(1)).is_same(before[1])
	assert_bool(_parameter(node, 0, "has_colour")).is_true()
	assert_float(_parameter(node, 0, "size_m")).is_equal_approx(SIZE_M, 1e-6)
	var mean: Color = _parameter(node, 0, "mean_colour")
	assert_float(mean.b).is_equal_approx(0.75, 0.02)
	_use([_item("stones")], {})
	await materials.refresh()
	assert_object(node.mesh.surface_get_material(0)).is_same(before[0])


func test_a_picture_kept_for_other_projects_shows_the_material_as_built() -> void:
	var node := _node(["ObjectMaterial_steel"])
	var before := node.mesh.surface_get_material(0)
	var materials := _materials()
	_use([_item("net")], {"steel": "net"})
	await materials.refresh()
	var picture: MeshInstance3D = auto_free(MeshInstance3D.new())
	picture.mesh = node.mesh
	assert_object(picture.get_active_material(0)).is_not_same(before)
	TexturedMaterials.show_built(picture)
	assert_object(picture.get_active_material(0)).is_same(before)


func test_closing_the_materials_gives_every_mesh_its_own_back() -> void:
	var node := _node(["Junction_ballast"])
	var before := node.mesh.surface_get_material(0)
	var materials := _materials()
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	assert_object(node.mesh.surface_get_material(0)).is_not_same(before)
	remove_child(materials)
	assert_object(node.mesh.surface_get_material(0)).is_same(before)
	assert_object(TexturedMaterials.active()).is_null()


func test_a_node_that_enters_later_and_a_material_set_again_are_dressed() -> void:
	var materials := _materials()
	_use([_item("stones")], {"top": "stones"})
	await materials.refresh()
	var node := _node(["CorridorMaterial_top_Current"])
	await get_tree().process_frame
	await get_tree().process_frame
	assert_object(node.mesh.surface_get_material(0)).is_instanceof(ShaderMaterial)
	# The corridor sets its material again when it goes stale, and again when it is current.
	var stale := _named("CorridorMaterial_top_Stale")
	node.mesh.surface_set_material(0, stale)
	TexturedMaterials.dress(node.mesh)
	assert_object(node.mesh.surface_get_material(0)).is_same(stale)
	node.mesh.surface_set_material(0, _named("CorridorMaterial_top_Current"))
	TexturedMaterials.dress(node.mesh)
	assert_object(node.mesh.surface_get_material(0)).is_instanceof(ShaderMaterial)


func test_a_name_of_its_own_comes_before_the_common_one() -> void:
	var node := _node(["CorridorMaterial_slope_Current", "CorridorMaterial_top_Current", "Junction_road", "Junction_bearer"])
	var materials := _materials()
	_use([_item("green"), _item("stone"), _item("tar"), _item("wood")], {"grass": "green", "slope": "stone", "asphalt": "tar", "sleeper": "wood"})
	await materials.refresh()
	var names := range(4).map(func(surface: int) -> String: return node.mesh.surface_get_material(surface).resource_name)
	assert_array(names).is_equal(["Textured_stone", "Textured_green", "Junction_road", "Textured_wood"])


func test_a_see_through_surface_of_the_design_keeps_its_own() -> void:
	var node := _node(["Junction_ballast"])
	(node.mesh.surface_get_material(0) as StandardMaterial3D).transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	var materials := _materials()
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	assert_object(node.mesh.surface_get_material(0)).is_instanceof(StandardMaterial3D)


# --- one material for a definition, and both looks ----------------------------------------------------------

func test_many_meshes_share_one_material_for_a_definition_in_both_looks() -> void:
	var nodes := range(5).map(func(_i: int) -> MeshInstance3D: return _node(["TrackMaterial_Ballast_Placeholder"]))
	nodes.append(_node(["Junction_ballast"]))
	var materials := _materials()
	_use([_item("stones", {"mapping": "surface"})], {"ballast": "stones"})
	await materials.refresh()
	assert_int(materials.material_count()).is_equal(1)
	var shared: ShaderMaterial = nodes[0].mesh.surface_get_material(0)
	for node: MeshInstance3D in nodes:
		assert_object(node.mesh.surface_get_material(0)).is_same(shared)
	assert_int(shared.get_shader_parameter("mapping")).is_equal(TexturedMaterials.SURFACE)
	assert_float(shared.get_shader_parameter("detail")).is_equal(0.0)
	Session.view().set_look(ViewState.PRESENTATION)
	assert_float(shared.get_shader_parameter("detail")).is_equal(1.0)
	assert_object(nodes[0].mesh.surface_get_material(0)).is_same(shared)
	assert_int(materials.material_count()).is_equal(1)


func test_an_item_has_no_stations_and_the_ground_no_frame_of_its_own() -> void:
	var node := _node(["ObjectMaterial_concrete", "Junction_ballast"])
	var materials := _materials()
	_use([_item("along", {"mapping": "surface"}), _item("own", {"mapping": "item"})], {"concrete": "along", "ballast": "own"})
	await materials.refresh()
	assert_int(_parameter(node, 0, "mapping")).is_equal(TexturedMaterials.ITEM)
	assert_int(_parameter(node, 1, "mapping")).is_equal(TexturedMaterials.WORLD)


func test_the_sleepers_are_drawn_with_it_but_for_the_xray_view() -> void:
	var field: SleeperField = auto_free(SleeperField.new())
	add_child(field)
	var before := field.material_override
	var materials := _materials()
	_use([_item("wood")], {"sleeper": "wood"})
	await materials.refresh()
	assert_object(field.material_override).is_not_same(before)
	Session.view().set_mode(ViewState.XRAY)
	await get_tree().process_frame
	assert_object(field.material_override).is_same(before)
	Session.view().set_mode(ViewState.REALISTIC)
	await get_tree().process_frame
	assert_object(field.material_override).is_not_same(before)


func test_an_opacity_below_one_lets_what_is_behind_through() -> void:
	var node := _node(["ObjectMaterial_steel"])
	var materials := _materials()
	_use([_item("net", {"opacity": 0.4})], {"steel": "net"})
	await materials.refresh()
	assert_object((node.mesh.surface_get_material(0) as ShaderMaterial).shader).is_same(TexturedMaterials.CLEAR)


# --- the origin ---------------------------------------------------------------------------------------------

## Where in the image the shader draws the base-relative point `p` on each axis, in metres from its edge.
func _place(node: MeshInstance3D, p: PackedFloat64Array) -> Vector3:
	var shift: Vector3 = _parameter(node, 0, "world_shift")
	var at := Origin.local_of(p) + shift
	return Vector3(fposmod(at.x, SIZE_M), fposmod(at.y, SIZE_M), fposmod(at.z, SIZE_M))


func test_the_image_stays_on_its_place_when_the_origin_moves() -> void:
	var node := _node(["TrackMaterial_Ballast_Placeholder"])
	var materials := _materials()
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	for far: float in [3000.0, 81234.0]:
		var p := PackedFloat64Array([far + 0.31, 12.17, -2.0 * far - 0.42])
		var expected := Vector3(fposmod(p[0], SIZE_M), fposmod(p[1], SIZE_M), fposmod(p[2], SIZE_M))
		for origin: Array in [[far, 0.0, -2.0 * far], [far + 1024.0, 33.0, -2.0 * far + 517.0]]:
			Origin.shift_to(origin[0], origin[1], origin[2])
			assert_vector(_place(node, p)).is_equal_approx(expected, Vector3.ONE * 2e-4)
			var shift: Vector3 = _parameter(node, 0, "world_shift")
			assert_float(shift[shift.max_axis_index()]).is_less(SIZE_M + 1e-6)


# --- the memory ---------------------------------------------------------------------------------------------

func test_the_plan_halves_the_largest_images_until_all_fit() -> void:
	var images := {
		"colour|a": {"role": "colour", "width": 4096, "height": 4096},
		"normal|b": {"role": "normal", "width": 4096, "height": 4096},
		"colour|c": {"role": "colour", "width": 256, "height": 256},
	}
	var sum := func(plan: Dictionary) -> int:
		var total := 0
		for key: String in images:
			var side := int(images[key]["width"]) >> int(plan[key])
			total += TextureStore.bytes_of(side, side, images[key]["role"])
		return total
	var free_plan := TextureStore.plan(images, TextureStore.BUDGET_BYTES)
	assert_dict(free_plan).is_equal({"colour|a": 0, "normal|b": 0, "colour|c": 0})
	var room := 40 * 1024 * 1024
	var tight := TextureStore.plan(images, room)
	assert_int(sum.call(tight)).is_less_equal(room)
	assert_int(tight["colour|c"]).is_equal(0)
	assert_int(tight["colour|a"]).is_equal(1)
	assert_int(sum.call(TextureStore.plan(images, 100))).is_less(1000)


func test_the_textures_stay_within_the_budget_and_say_so() -> void:
	var materials := _materials()
	materials.store().budget = 2000
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	assert_int(materials.store().used_bytes()).is_between(1, 2000)
	assert_int(materials.store().scaled_down()).is_equal(1)
	assert_int(materials.store().texture("colour", "image").get_width()).is_equal(16)
	materials.store().budget = TextureStore.BUDGET_BYTES
	await materials.refresh()
	assert_int(materials.store().scaled_down()).is_equal(0)
	var full := materials.store().texture("colour", "image")
	assert_int(full.get_width()).is_equal(64)
	assert_int(materials.store().used_bytes()).is_equal(full.get_image().get_data_size())
	assert_int(materials.store().used_bytes()).is_equal(TextureStore.bytes_of(64, 32, "colour"))


func test_an_image_is_fetched_once_and_dropped_with_its_last_use() -> void:
	var materials := _materials()
	_use([_item("a"), _item("b", {"size_m": 2.0}), _item("spare", {"images": [{"role": "colour", "sha256": "other", "width": 8, "height": 8}]})],
		{"ballast": "a", "concrete": "b"})
	await materials.refresh()
	await materials.refresh()
	assert_int(materials.store().fetch_count()).is_equal(1)
	assert_int(materials.store().texture_count()).is_equal(1)
	_use([_item("a"), _item("b")], {})
	await materials.refresh()
	assert_int(materials.store().used_bytes()).is_equal(0)


func test_a_read_asked_for_during_another_returns_with_what_is_newer() -> void:
	var materials := _materials()
	_use([_item("old")], {})
	materials.refresh()
	_use([_item("old"), _item("new")], {})
	await materials.refresh()
	assert_dict(materials.definition("new")).is_not_empty()


func test_an_image_that_does_not_decode_leaves_the_colour() -> void:
	_bytes = PackedByteArray([0x89, 0x50, 1, 2, 3, 4, 5, 6])
	var node := _node(["Junction_ballast"])
	var materials := _materials()
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	assert_bool(_parameter(node, 0, "has_colour")).is_false()


# --- an object's own ----------------------------------------------------------------------------------------

func test_an_objects_own_materials_draw_a_mesh_of_their_own() -> void:
	var node := _node(["ObjectMaterial_steel", "ObjectMaterial_concrete"])
	var mesh := node.mesh as ArrayMesh
	var materials := _materials()
	var one := _item("one", {"objects": 1})
	_use([one, _item("two"), _item("three")], {"steel": "three"})
	await materials.refresh()
	assert_object(TexturedMaterials.own_mesh(mesh, {})).is_same(mesh)
	var own := TexturedMaterials.own_mesh(mesh, {"*": "one", "steel": "two"})
	assert_object(own).is_not_same(mesh)
	assert_object(TexturedMaterials.own_mesh(mesh, {"steel": "two", "*": "one"})).is_same(own)
	assert_str(own.surface_get_material(0).resource_name).is_equal("Textured_two")
	assert_str(own.surface_get_material(1).resource_name).is_equal("Textured_one")
	assert_str(mesh.surface_get_material(0).resource_name).is_equal("Textured_three")
	assert_str(mesh.surface_get_material(1).resource_name).is_equal("ObjectMaterial_concrete")
	assert_array(Array(TexturedMaterials.mesh_names(own))).is_equal(["steel", "concrete"])


func test_the_mesh_of_an_object_with_its_own_materials_goes_with_its_last_object() -> void:
	var mesh := _node(["ObjectMaterial_steel"]).mesh as ArrayMesh
	var materials := _materials()
	_use([_item("one", {"objects": 1}), _item("two", {"objects": 1})], {})
	await materials.refresh()
	var drawn := MeshInstance3D.new()
	drawn.mesh = TexturedMaterials.own_mesh(mesh, {"*": "one"})
	var held: WeakRef = weakref(drawn.mesh)
	TexturedMaterials.own_mesh(mesh, {"*": "two"})
	assert_bool(held.get_ref() != null).is_true()
	drawn.free()
	TexturedMaterials.own_mesh(mesh, {"steel": "two"})
	assert_bool(held.get_ref() == null).is_true()


# --- the presentation look's patterns -----------------------------------------------------------------------

func test_a_track_dressed_by_the_pattern_look_is_found_by_the_name_it_was_built_with() -> void:
	var node := _node(["Junction_ballast"])
	var built := node.mesh.surface_get_material(0)
	var pattern := ShaderMaterial.new()
	node.mesh.set_meta(TexturedMaterials.PATTERNED_META, [built])
	node.mesh.surface_set_material(0, pattern)
	var materials := _materials()
	_use([_item("stones")], {"ballast": "stones"})
	await materials.refresh()
	assert_str(node.mesh.surface_get_material(0).resource_name).is_equal("Textured_stones")
	_use([_item("stones")], {})
	await materials.refresh()
	assert_object(node.mesh.surface_get_material(0)).is_same(pattern)


## The two dressings together (the merge of T-277 and T-278): a definition taken away while the pattern look is on leaves the pattern, not the
## plain material, whichever of the two dressed the surface first; and the engineering look gives the built materials back.
func test_a_definition_taken_away_in_the_pattern_look_leaves_the_pattern() -> void:
	var node := _node(["TrackMaterial_Ballast_Placeholder", "TrackMaterial_Rail_Placeholder"])
	var built := [node.mesh.surface_get_material(0), node.mesh.surface_get_material(1)]
	var patterns := [PresentationSurfaces.twin_of(built[0]), PresentationSurfaces.twin_of(built[1])]
	assert_object(patterns[0]).is_not_null()
	var materials := _materials()
	for definition_first: bool in [true, false]:
		if not definition_first:
			PresentationSurfaces.apply(ViewState.PRESENTATION, self)
		_use([_item("stones")], {"ballast": "stones"})
		await materials.refresh()
		if definition_first:
			PresentationSurfaces.apply(ViewState.PRESENTATION, self)
		materials.dress_all()
		assert_str(node.mesh.surface_get_material(0).resource_name).is_equal("Textured_stones")
		assert_object(node.mesh.surface_get_material(1)).is_same(patterns[1])
		_use([_item("stones")], {})
		await materials.refresh()
		assert_object(node.mesh.surface_get_material(0)).append_failure_message("definition first: %s" % definition_first).is_same(patterns[0])
		PresentationSurfaces.apply(ViewState.ENGINEERING, self)
		materials.dress_all()
		assert_object(node.mesh.surface_get_material(0)).is_same(built[0])
		assert_object(node.mesh.surface_get_material(1)).is_same(built[1])

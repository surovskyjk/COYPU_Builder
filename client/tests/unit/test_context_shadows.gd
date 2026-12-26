extends GdUnitTestSuite
## Context shadows and the extra tree set (T-245, F175, ADR 0025 §3 and 0011): each context material has an opaque variant that writes no
## ALPHA, so the buildings and trees cast shadows; the context field uses it in the presentation look while the x-ray fade is off, in
## both MSAA flavours; a switch swaps materials and visible counts only. The engineering and VR looks draw the trees of set 0, the
## presentation look both sets. Synthetic arrays only; no backend.

## The keys with an opaque variant: the buildings, the canopy, the tree models and the IFC model families.
const OPAQUE_KEYS: Array[String] = [
	"building_wall", "building_roof", "canopy", "canopy_edge", "tree_broadleaf", "tree_conifer", "shrub",
	"ifc_wall", "ifc_slab", "ifc_column", "ifc_railing", "ifc_geographic", "ifc_other",
]


func before_test() -> void:
	_reset()


func after_test() -> void:
	_reset()
	ContextMaterials.use_coverage(false)
	Session.set_context_data_sources([] as Array[Dictionary])


func _reset() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_mode(ViewState.REALISTIC)


## One tree of the wire: its crown radius on x and z, its height on y, then its origin (as test_context_tile's).
static func _tree_row(radius: float, height: float, origin: Vector3) -> Array:
	return [radius, 0.0, 0.0, 0.0, height, 0.0, 0.0, 0.0, radius, origin.x, origin.y, origin.z]


static func _flat(rows: Array) -> PackedFloat32Array:
	var flat := PackedFloat32Array()
	for row: Array in rows:
		for value: float in row:
			flat.append(value)
	return flat


## An instance set of the wire with its `set` blob.
static func _tree_set(model: String, rows: Array, owners: Array, sets: Array) -> Dictionary:
	return {"name": model, "model": model, "transforms": _flat(rows), "object_index": PackedInt32Array(owners), "set": PackedByteArray(sets)}


static func _square_spec(name: String, material: String) -> Dictionary:
	var positions := PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(10.0, 0.0, 0.0), Vector3(10.0, 0.0, 10.0), Vector3(0.0, 0.0, 10.0)])
	var normals := PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP])
	return {"name": name, "material": material, "positions": positions, "normals": normals,
		"indices": PackedInt32Array([0, 1, 2, 0, 2, 3]), "object_ranges": PackedInt32Array([0, 6])}  # fmt: skip


static func _job(surfaces: Array, sets: Array, object_count: int) -> Dictionary:
	var job := {"surfaces": surfaces, "instance_specs": sets, "object_count": object_count}
	ContextTile.build_job(job)
	return job


## A tile with walls, roofs and a canopy, and five broadleaves: three of set 0 and two of set 1, in two 256 m cells (three trees and two).
func _tile() -> ContextTile:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, PackedFloat64Array([0.0, 0.0, 0.0]), [{"id": "wood"}])
	var rows := [
		_tree_row(1.0, 4.0, Vector3(10.0, 0.0, -10.0)), _tree_row(1.0, 4.0, Vector3(20.0, 0.0, -10.0)),
		_tree_row(1.0, 4.0, Vector3(300.0, 0.0, -10.0)), _tree_row(1.0, 4.0, Vector3(30.0, 0.0, -10.0)),
		_tree_row(1.0, 4.0, Vector3(310.0, 0.0, -10.0)),
	]
	var job := _job(
		[_square_spec("walls", "building_wall"), _square_spec("roofs", "building_roof"), _square_spec("canopy_top", "canopy")],
		[_tree_set("tree_broadleaf", rows, [0, 0, 0, 0, 0], [0, 0, 0, 1, 1])], 1)
	tile.set_built(job["built"])
	tile.set_instance_sets(job["instances"])
	return tile


# --- the opaque variant (contract 1) ---


func test_the_opaque_variant_writes_no_alpha_and_keeps_the_colour_and_the_tint() -> void:
	for code: String in [ContextMaterials.SHADER_CODE, ContextMaterials.TREE_CODE]:
		assert_bool(code.contains("ALPHA = alpha;")).is_true()
		var opaque := ContextMaterials.opaque_code(code)
		assert_bool(opaque.contains("ALPHA")).override_failure_message(opaque).is_false()
		assert_bool(opaque.contains("depth_draw_always")).is_false()
		assert_bool(opaque.contains("ALBEDO = colour;")).is_true()
		assert_bool(opaque.contains("ROUGHNESS = roughness;")).is_true()
		assert_bool(opaque.contains("colour = mix(colour, select_colour.rgb, 0.5);")).is_true()
		assert_bool(opaque.contains("instance uniform int selected_object = -1;")).is_true()


func test_every_surface_and_tree_key_has_an_opaque_variant_of_the_same_colour() -> void:
	for key: String in OPAQUE_KEYS:
		var today := ContextMaterials.for_key(key) as ShaderMaterial
		var opaque := ContextMaterials.opaque_for_key(key) as ShaderMaterial
		assert_object(opaque).override_failure_message(key).is_not_null()
		assert_bool(opaque == today).override_failure_message(key).is_false()
		assert_object(ContextMaterials.opaque_for_key(key)).is_same(opaque)
		# T-318: a tree's leaves are cut out by ALPHA's threshold, which stays in the opaque pass and casts a shadow; nothing is blended.
		var tree := ContextMaterials.TREE_KEYS.has(key)
		assert_bool(opaque.shader.code.contains("ALPHA")).override_failure_message(key).is_equal(tree)
		assert_bool(opaque.shader.code.contains("ALPHA_SCISSOR_THRESHOLD")).override_failure_message(key).is_equal(tree)
		for parameter: String in ["albedo_colour", "select_colour"] if tree else ["albedo_colour", "roughness", "select_colour"]:
			assert_that(opaque.get_shader_parameter(parameter)).override_failure_message("%s %s" % [key, parameter]) \
				.is_equal(today.get_shader_parameter(parameter))
		assert_object(ContextMaterials.material_for(key, true)).is_same(opaque)
		assert_object(ContextMaterials.material_for(key, false)).is_same(today)
	assert_object(ContextMaterials.opaque_for_key("no_such_key")).is_null()
	# T-318: the water of the looks reflects the sky and is opaque.
	assert_object(ContextMaterials.opaque_for_key(WaterMaterial.WATER)).is_same(WaterSurface.for_key(WaterMaterial.WATER))


## Contract 1: the MSAA flavour has the same pair. The see-through material takes the coverage flavour, and the opaque variant, which has
## nothing to hash or cover, is the same code in both. The leafy trees' opaque variant (T-318) smooths its cut edges by coverage.
func test_the_msaa_flavour_pairs_the_coverage_material_with_the_same_opaque_variant() -> void:
	var wall := ContextMaterials.for_key("building_wall") as ShaderMaterial
	var opaque_wall := ContextMaterials.opaque_for_key("building_wall") as ShaderMaterial
	var opaque_tree := ContextMaterials.opaque_for_key("tree_conifer") as ShaderMaterial
	var before := [opaque_wall.shader.code, opaque_tree.shader.code]
	ContextMaterials.use_coverage(true)
	assert_bool(wall.shader.code.contains("alpha_to_coverage")).is_true()
	assert_str(opaque_wall.shader.code).is_equal(before[0])
	assert_str(TerrainMaterial.flavour(before[0], true)).is_equal(before[0])
	assert_bool(opaque_tree.shader.code.contains("alpha_to_coverage")).is_true()
	ContextMaterials.use_coverage(false)
	assert_bool(wall.shader.code.contains("alpha_to_coverage")).is_false()
	assert_str(opaque_wall.shader.code).is_equal(before[0])
	assert_str(opaque_tree.shader.code).is_equal(before[1])


## Contract 1 and mutant 1: the opaque variant only in presentation and only while the x-ray fade is off; X-ray and Diagnostics fade the
## context through ALPHA, so they keep today's materials.
func test_the_opaque_variant_is_used_in_presentation_only_while_the_xray_fade_is_off() -> void:
	for mode: StringName in ViewState.MODES:
		var faded := mode == ViewState.XRAY or mode == ViewState.DIAGNOSTICS
		assert_bool(ViewLook.context_opaque(ViewState.PRESENTATION, mode)).override_failure_message(String(mode)).is_equal(not faded)
		assert_bool(ViewLook.context_opaque(ViewState.ENGINEERING, mode)).is_false()
		assert_bool(ViewLook.context_opaque(ViewState.VR, mode)).is_equal(not faded)  # T-318: the headset shows the same surroundings


## Contract 2 and mutant 3: engineering and VR draw set 0 alone; presentation draws both.
func test_only_the_presentation_look_draws_the_extra_set() -> void:
	assert_bool(ViewLook.draws_extra_trees(ViewState.PRESENTATION)).is_true()
	assert_bool(ViewLook.draws_extra_trees(ViewState.ENGINEERING)).is_false()
	assert_bool(ViewLook.draws_extra_trees(ViewState.VR)).is_false()


# --- the tile ---


func test_a_switch_swaps_the_materials_and_adds_or_removes_no_node() -> void:
	var tile := _tile()
	var nodes := tile.get_children()
	tile.apply_look(true, false)
	assert_array(tile.get_children()).is_equal(nodes)
	# T-250: in presentation the walls, roofs and canopy take their procedural family, the trees their opaque variant
	assert_object(tile.mesh_instance("walls").material_override).is_same(PresentationMaterials.for_name("building_wall"))
	assert_object(tile.mesh_instance("roofs").material_override).is_same(PresentationMaterials.for_name("building_roof"))
	assert_object(tile.mesh_instance("canopy_top").material_override).is_same(PresentationMaterials.for_name("canopy"))
	for node: MultiMeshInstance3D in tile.multimesh_instances("tree_broadleaf"):
		assert_object(node.material_override).is_same(ContextMaterials.opaque_for_key("tree_broadleaf"))
	tile.apply_look(false, false)
	assert_array(tile.get_children()).is_equal(nodes)
	assert_object(tile.mesh_instance("walls").material_override).is_same(ContextMaterials.for_key("building_wall"))
	for node: MultiMeshInstance3D in tile.multimesh_instances("tree_broadleaf"):
		assert_object(node.material_override).is_same(ContextMaterials.for_key("tree_broadleaf"))


## The extra set draws in nodes of its own, one per cell after every cell of set 0, which the look shows or hides.
func test_the_extra_set_draws_in_nodes_of_its_own_that_the_look_shows() -> void:
	var tile := _tile()
	var cells := tile.multimesh_instances("tree_broadleaf")
	var nodes := tile.get_children()
	assert_int(tile.set_count("tree_broadleaf", 0)).is_equal(3)
	assert_int(tile.set_count("tree_broadleaf", 1)).is_equal(2)
	# Set 0: the first cell (x < 256 m) holds trees 0 and 1, the second tree 2; set 1: tree 3 in the first cell, tree 4 in the second.
	assert_array(cells.map(func(node: MultiMeshInstance3D) -> int: return node.multimesh.instance_count)).is_equal([2, 1, 1, 1])
	assert_array(cells.map(func(node: MultiMeshInstance3D) -> bool: return node.visible)).is_equal([true, true, false, false])
	assert_str(String(cells[2].name)).ends_with("_extra")
	for node: MultiMeshInstance3D in cells:
		assert_int(node.multimesh.visible_instance_count).is_equal(-1)
	tile.apply_look(false, true)
	assert_array(cells.map(func(node: MultiMeshInstance3D) -> bool: return node.visible)).is_equal([true, true, true, true])
	tile.apply_look(true, false)
	assert_array(cells.map(func(node: MultiMeshInstance3D) -> bool: return node.visible)).is_equal([true, true, false, false])
	assert_array(tile.get_children()).is_equal(nodes)


func test_a_tile_of_set_zero_alone_draws_every_tree_as_before() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	var spec := _tree_set("shrub", [_tree_row(1.0, 2.0, Vector3(5.0, 0.0, -5.0)), _tree_row(1.0, 2.0, Vector3(9.0, 0.0, -5.0))], [0, 0], [])
	spec.erase("set")
	var job := _job([], [spec], 1)
	tile.set_instance_sets(job["instances"])
	assert_int(tile.set_count("shrub", 0)).is_equal(2)
	assert_int(tile.multimesh_instances("shrub").size()).is_equal(1)
	tile.apply_look(false, true)
	assert_int(tile.multimesh_instances("shrub").size()).is_equal(1)
	assert_bool(tile.multimesh_instance("shrub").visible).is_true()


## Criterion 1 (engineering unchanged): the nodes of set 0 are those of a reply without the extra set, the same names, buffers and
## bounds, so their range and culling are as before; the extra set, interleaved in the cells, lives only in its own nodes.
func test_the_nodes_of_set_zero_are_those_of_a_reply_without_the_extra_set() -> void:
	var today := [
		_tree_row(1.0, 3.0, Vector3(1.0, 0.0, -1.0)), _tree_row(2.0, 4.0, Vector3(20.0, 0.0, -30.0)),
		_tree_row(1.5, 5.0, Vector3(300.0, 0.0, -3.0)),
	]
	var extra := [_tree_row(1.0, 9.0, Vector3(250.0, 0.0, -200.0)), _tree_row(1.0, 6.0, Vector3(40.0, 0.0, -255.0))]
	var before: ContextTile = auto_free(ContextTile.new())
	var spec := _tree_set("tree_conifer", today, [0, 0, 0], [])
	spec.erase("set")
	before.set_instance_sets(_job([], [spec], 1)["instances"])
	var after: ContextTile = auto_free(ContextTile.new())
	after.set_instance_sets(_job([], [_tree_set("tree_conifer", today + extra, [0, 0, 0, 0, 0], [0, 0, 0, 1, 1])], 1)["instances"])
	var old := before.multimesh_instances("tree_conifer")
	var new := after.multimesh_instances("tree_conifer")
	assert_int(old.size()).is_equal(2)
	assert_int(new.size()).is_equal(3)
	for n in old.size():
		assert_str(String(new[n].name)).is_equal(String(old[n].name))
		assert_array(Array(new[n].multimesh.buffer)).is_equal(Array(old[n].multimesh.buffer))
		assert_that(new[n].multimesh.get_aabb()).is_equal(old[n].multimesh.get_aabb())
		assert_bool(new[n].visible).is_true()
	assert_bool(new[2].visible).is_false()
	assert_int(new[2].multimesh.instance_count).is_equal(2)


## A cell's trees of each set are drawn in the set's order, each buffer row as the tile's own data gives it.
func test_each_sets_nodes_hold_its_trees_in_the_sets_order() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	var rows := [
		_tree_row(1.0, 3.0, Vector3(1.0, 0.0, -1.0)), _tree_row(1.0, 4.0, Vector3(2.0, 0.0, -2.0)),
		_tree_row(1.0, 5.0, Vector3(3.0, 0.0, -3.0)), _tree_row(1.0, 6.0, Vector3(4.0, 0.0, -4.0)),
	]
	var job := _job([], [_tree_set("tree_conifer", rows, [0, 0, 0, 0], [1, 0, 1, 0])], 1)
	tile.set_instance_sets(job["instances"])
	var nodes := tile.multimesh_instances("tree_conifer")
	assert_int(nodes.size()).is_equal(2)
	for part: int in 2:
		var order: Array = [[1, 3], [0, 2]][part]
		var buffer := nodes[part].multimesh.buffer
		for drawn in order.size():
			var index: int = order[drawn]
			var expected := ContextTile.expected_row(tile.instance_transform("tree_conifer", index), ContextTile.variation_of(index), 0)
			assert_array(Array(buffer.slice(16 * drawn, 16 * drawn + 16))).is_equal(Array(expected))
	assert_dict(tile.readback_check(8)).is_equal({"checked": 4, "mismatches": 0})


func test_an_extra_tree_is_picked_only_while_the_extra_set_is_drawn() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, PackedFloat64Array([0.0, 0.0, 0.0]), [{"id": "wood"}, {"id": "other"}])
	var job := _job([], [_tree_set("tree_broadleaf", [_tree_row(1.0, 4.0, Vector3(10.0, 0.0, -10.0))], [1], [1])], 2)
	tile.set_instance_sets(job["instances"])
	var from := Vector3(10.0, 2.0, 20.0)
	assert_dict(tile.pick(from, Vector3(0.0, 0.0, -1.0))).is_empty()
	tile.apply_look(false, true)
	assert_int(int(tile.pick(from, Vector3(0.0, 0.0, -1.0)).get("object", -1))).is_equal(1)
	tile.apply_look(false, false)
	assert_dict(tile.pick(from, Vector3(0.0, 0.0, -1.0))).is_empty()


func test_a_set_blob_of_another_length_or_an_unknown_set_refuses_the_instance_set() -> void:
	var rows := [_tree_row(1.0, 4.0, Vector3(10.0, 0.0, -10.0)), _tree_row(1.0, 4.0, Vector3(12.0, 0.0, -10.0))]
	assert_array(_job([], [_tree_set("tree_broadleaf", rows, [0, 0], [0])], 1)["instances"]).is_empty()
	assert_array(_job([], [_tree_set("tree_broadleaf", rows, [0, 0], [0, 2])], 1)["instances"]).is_empty()
	assert_int((_job([], [_tree_set("tree_broadleaf", rows, [0, 0], [0, 1])], 1)["instances"] as Array).size()).is_equal(1)


# --- the field, driven by the view ---


## A reply of one vegetation tile, its trees of set 0 and set 1 on the wire, installed as the field installs a reply.
func _install_reply(field: ContextField, ty: int) -> ContextTile:
	var key := ContextField.key_of("vegetation", 0, ty)
	field._listed[key] = {"origin": Vector3.ZERO, "edge_m": 512.0, "digest": "d"}
	var rows := [_tree_row(1.0, 4.0, Vector3(10.0, 0.0, -10.0)), _tree_row(1.0, 4.0, Vector3(20.0, 0.0, -10.0))]
	var envelope := IpcEnvelope.new()
	envelope.result = {
		"origin": [0.0, 0.0, 0.0], "objects": [{"id": "wood"}], "thinned": false,
		"surfaces": [{"name": "canopy_top", "material": "canopy"}],
		"instances": [{"name": "tree_broadleaf", "model": "tree_broadleaf", "count": 2}],
	}
	var canopy := _square_spec("canopy_top", "canopy")
	envelope.blobs = {
		"canopy_top.positions": canopy["positions"], "canopy_top.normals": canopy["normals"],
		"canopy_top.indices": canopy["indices"], "canopy_top.object_ranges": canopy["object_ranges"],
		"tree_broadleaf.transforms": _flat(rows), "tree_broadleaf.object_index": PackedInt32Array([0, 0]),
		"tree_broadleaf.set": PackedByteArray([0, 1]),
	}
	field._start_job(key, envelope, field._revision)
	var task_id: int = field._jobs.keys()[0]
	WorkerThreadPool.wait_for_task_completion(task_id)
	var job: Dictionary = field._jobs[task_id]
	field._jobs.erase(task_id)
	field._install(job)
	return field.tile_at(key)


func _state(tile: ContextTile) -> Array:
	var cells := tile.multimesh_instances("tree_broadleaf")
	return [
		tile.mesh_instance("canopy_top").material_override == PresentationMaterials.for_name("canopy"),  # T-250: its family
		cells[0].material_override == ContextMaterials.opaque_for_key("tree_broadleaf"),
		cells[1].visible,
	]


## Contract 1 and 2 through the view: the look and the mode drive the field's tiles, and a tile that attaches later takes the same state.
## A switch adds or removes no node. Mutants 1 and 3: X-ray in presentation keeps today's materials; engineering and VR draw set 0 alone.
func test_the_view_drives_the_materials_and_the_extra_set_of_every_tile() -> void:
	var field: ContextField = auto_free(ContextField.new())
	add_child(field)
	var tile := _install_reply(field, 0)
	assert_array(_state(tile)).is_equal([false, false, false])
	var nodes := tile.get_children()
	Session.view().set_look(ViewState.PRESENTATION)
	assert_bool(field.opaque_materials()).is_true()
	assert_bool(field.extra_trees_drawn()).is_true()
	assert_array(_state(tile)).is_equal([true, true, true])
	Session.view().set_mode(ViewState.XRAY)
	assert_array(_state(tile)).is_equal([false, false, true])
	Session.view().set_mode(ViewState.DIAGNOSTICS)
	assert_array(_state(tile)).is_equal([false, false, true])
	Session.view().set_mode(ViewState.REALISTIC)
	assert_array(_state(tile)).is_equal([true, true, true])
	var later := _install_reply(field, 1)
	assert_array(_state(later)).is_equal([true, true, true])
	Session.view().set_look(ViewState.VR)  # T-318: the same materials, without the extra set
	assert_array(_state(tile)).is_equal([true, true, false])
	assert_array(_state(later)).is_equal([true, true, false])
	Session.view().set_look(ViewState.ENGINEERING)
	assert_array(_state(tile)).is_equal([false, false, false])
	assert_bool(field.opaque_materials()).is_false()
	assert_bool(field.extra_trees_drawn()).is_false()
	assert_array(tile.get_children()).is_equal(nodes)

extends GdUnitTestSuite
## T-250 contract 5 (F217): in the presentation look, a context node whose key has a procedural family in
## `presentation_materials.json` is drawn with that family's material, the IFC model families included; the engineering look keeps
## today's material. A switch of the look adds or removes no node and queues no request. Synthetic arrays only; no backend.

const MODEL_KEYS: Array[String] = ["ifc_wall", "ifc_slab", "ifc_column", "ifc_railing", "ifc_geographic", "ifc_other"]


func before_test() -> void:
	_reset()


func after_test() -> void:
	_reset()


func _reset() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Session.view().set_mode(ViewState.REALISTIC)


static func _square(name: String) -> Dictionary:
	var positions := PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(10.0, 0.0, 0.0), Vector3(10.0, 0.0, 10.0), Vector3(0.0, 0.0, 10.0)])
	var normals := PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP])
	return {"name": name, "positions": positions, "normals": normals, "indices": PackedInt32Array([0, 1, 2, 0, 2, 3]),
		"object_ranges": PackedInt32Array([0, 6])}  # fmt: skip


## A reply of one tile of an imported IFC model, one surface per class family, installed as the field installs a reply.
func _install_model_reply(field: ContextField) -> ContextTile:
	var key := ContextField.key_of("models", 0, 0)
	field._listed[key] = {"origin": Vector3.ZERO, "edge_m": 512.0, "digest": "d"}
	var surfaces: Array = []
	var blobs := {}
	for material: String in MODEL_KEYS:
		var name := "%s_surface" % material
		surfaces.append({"name": name, "material": material})
		var square := _square(name)
		for part: String in ["positions", "normals", "indices", "object_ranges"]:
			blobs["%s.%s" % [name, part]] = square[part]
	var envelope := IpcEnvelope.new()
	envelope.result = {"origin": [0.0, 0.0, 0.0], "objects": [{"id": "model"}], "thinned": false, "surfaces": surfaces, "instances": []}
	envelope.blobs = blobs
	field._start_job(key, envelope, field._revision)
	var task_id: int = field._jobs.keys()[0]
	WorkerThreadPool.wait_for_task_completion(task_id)
	var job: Dictionary = field._jobs[task_id]
	field._jobs.erase(task_id)
	field._install(job)
	return field.tile_at(key)


func test_a_context_model_takes_its_family_in_presentation_and_keeps_its_material_in_engineering() -> void:
	var field: ContextField = auto_free(ContextField.new())
	add_child(field)
	var tile := _install_model_reply(field)
	assert_object(tile).is_not_null()
	var nodes := tile.get_children()
	var queued := field._request_queue.duplicate()
	var pending := field._pending.duplicate()
	for key: String in MODEL_KEYS:
		assert_object(tile.mesh_instance("%s_surface" % key).material_override).override_failure_message(key) \
			.is_same(ContextMaterials.for_key(key))
	Session.view().set_look(ViewState.PRESENTATION)
	for key: String in MODEL_KEYS:
		var family := PresentationMaterials.for_name(key)
		assert_object(family).override_failure_message(key).is_not_null()
		var drawn := tile.mesh_instance("%s_surface" % key).material_override
		assert_object(drawn).override_failure_message(key).is_same(family)
		assert_int(int((drawn as ShaderMaterial).get_shader_parameter("family"))) \
			.is_equal(PresentationMaterials.index_of(PresentationMaterials.family_of(key)))
	Session.view().set_look(ViewState.ENGINEERING)
	for key: String in MODEL_KEYS:
		assert_object(tile.mesh_instance("%s_surface" % key).material_override).override_failure_message(key) \
			.is_same(ContextMaterials.for_key(key))
	assert_array(tile.get_children()).is_equal(nodes)
	assert_array(field._request_queue).is_equal(queued)  # the switches queued no request
	assert_dict(field._pending).is_equal(pending)


## X-ray and Diagnostics fade the context through ALPHA, which the family shader does not write: in presentation they keep today's
## material, as T-245 decided for the opaque variant.
func test_the_fading_modes_keep_todays_material_in_presentation() -> void:
	var field: ContextField = auto_free(ContextField.new())
	add_child(field)
	var tile := _install_model_reply(field)
	Session.view().set_look(ViewState.PRESENTATION)
	for mode: StringName in [ViewState.XRAY, ViewState.DIAGNOSTICS]:
		Session.view().set_mode(mode)
		assert_object(tile.mesh_instance("ifc_wall_surface").material_override).override_failure_message(String(mode)) \
			.is_same(ContextMaterials.for_key("ifc_wall"))


## A key with no family keeps its opaque variant in presentation, and a tree model keeps its own, whose shade and tint come from each
## instance (a shrub has the grass family, but its trees keep the tree shader). The water keeps its own material, waves and all.
func test_a_key_without_a_family_and_a_tree_model_keep_their_opaque_variant() -> void:
	for key: String in [WaterMaterial.WATER, WaterMaterial.WATERCOURSE]:
		assert_object(ContextMaterials.drawn_material(key, true)).override_failure_message(key).is_same(WaterMaterial.for_key(key))
	for key: String in ["tree_broadleaf", "tree_conifer", "shrub"]:
		assert_object(ContextMaterials.drawn_material(key, true)).override_failure_message(key).is_same(ContextMaterials.opaque_for_key(key))
		assert_object(ContextMaterials.drawn_material(key, false)).is_same(ContextMaterials.for_key(key))
	assert_object(ContextMaterials.drawn_material("no_such_key", true)).is_null()


## The family shader keeps the context's selection tint: the object of each vertex is in UV2.x, and the node's `selected_object`.
func test_the_family_shader_keeps_the_selection_tint() -> void:
	var code := (PresentationMaterials.for_name("ifc_wall") as ShaderMaterial).shader.code
	assert_bool(code.contains("instance uniform int selected_object = -1;")).is_true()
	assert_bool(code.contains("colour = mix(colour, select_colour.rgb, 0.5);")).is_true()
	assert_bool(code.contains("ALPHA")).is_false()

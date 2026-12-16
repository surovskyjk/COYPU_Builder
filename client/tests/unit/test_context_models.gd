extends GdUnitTestSuite
## The products of an imported IFC model (T-226): the class-family material table, the `models` kind of the context field and the
## layer list, the Inspector's card of a product, and the pick of a product in a tile. Synthetic arrays only; no backend.

## The family surfaces `context.mesh` bakes for the `models` kind (`coypu_io_mesh.models.FAMILIES`), by their material keys.
const FAMILY_KEYS: Array[String] = ["ifc_wall", "ifc_slab", "ifc_column", "ifc_railing", "ifc_geographic", "ifc_other"]


func test_every_class_family_has_a_light_neutral_material_of_its_own() -> void:
	var colours: Array[Color] = []
	for key: String in FAMILY_KEYS:
		var material := ContextMaterials.for_key(key) as ShaderMaterial
		assert_object(material).override_failure_message("%s has no material" % key).is_not_null()
		var colour: Color = material.get_shader_parameter("albedo_colour")
		assert_float(colour.get_luminance()).override_failure_message("%s is too dark" % key).is_greater(0.45)
		# Neutral: no channel strays far from the others, so a product reads as built context, not as a design object.
		assert_float(maxf(colour.r, maxf(colour.g, colour.b)) - minf(colour.r, minf(colour.g, colour.b))).is_less(0.12)
		assert_float(float(material.get_shader_parameter("variation"))).is_equal(0.0)
		assert_bool(colours.has(colour)).override_failure_message("%s shares its colour" % key).is_false()
		colours.append(colour)
	assert_object(ContextMaterials.for_key("ifc_wall")).is_same(ContextMaterials.for_key("ifc_wall"))
	assert_object(ContextMaterials.for_key("ifc_no_such_family")).is_null()


func test_the_model_families_have_no_end_range_so_a_product_stays_drawn_while_its_tile_is() -> void:
	for key: String in FAMILY_KEYS:
		assert_float(ContextMaterials.range_of(key)).is_equal(0.0)


func test_the_models_kind_has_its_layer_in_the_field_and_in_the_layer_list() -> void:
	assert_bool(ContextField.KINDS.has("models")).is_true()
	assert_str(String(ContextField.CONTEXT_TITLES["models"])).is_equal("Models")
	var key := ContextField.key_of("models", 3, -4)
	assert_str(ContextField.kind_of(key)).is_equal("models")
	assert_bool(LayersPanel.CONTEXT_KINDS.has("models")).is_true()
	assert_bool(LayersPanel.GROUP_ORDER.has("models")).is_true()
	assert_str(LayersPanel.layer_title("models", "x")).is_equal("Models")
	assert_str(String(LayersPanel.context_titles()["models"])).is_equal("Models")
	assert_str(String(LayersPanel.hidden_tooltips()["models"])).is_equal("Hidden: left out of the 3D view")


func test_a_models_source_is_listed_among_the_context_sources_for_its_attribution() -> void:
	var sources: Array[Dictionary] = [{"id": "s1", "kind": "models", "name": "Sample bridge model", "attribution": "", "licence": ""}]
	var entries := ContextField.source_entries(["s1"], sources)
	assert_int(entries.size()).is_equal(1)
	assert_str(String(entries[0]["kind"])).is_equal("models")


func test_a_products_card_gives_its_class_its_name_and_its_containers_outermost_first() -> void:
	var info := {
		"id": "0123", "kind": "models", "global_id": "1Abc$Def_ghiJKLmnoPQRS", "ifc_class": "IfcSlab", "name": "Deck",
		"container": ["Sample site", "Sample bridge"],
	}
	var rows := InspectorPanel.model_rows(info)
	assert_array(rows.map(func(row: Dictionary) -> StringName: return row["key"])).is_equal([&"ifc_class", &"name", &"containers"])
	assert_array(rows.map(func(row: Dictionary) -> String: return row["caption"])).is_equal(["Class", "Name", "Containers"])
	assert_str(String(rows[0]["text"])).is_equal("IfcSlab")
	assert_str(String(rows[1]["text"])).is_equal("Deck")
	assert_str(String(rows[2]["text"])).is_equal("Sample site › Sample bridge")
	assert_str(String(InspectorPanel.context_headings()["models"])).is_equal("Model product")
	assert_str(String(InspectorPanel.context_kind_names()["models"])).is_equal("Models")


func test_a_product_with_no_name_and_no_container_shows_a_dash() -> void:
	var rows := InspectorPanel.model_rows({"kind": "models", "ifc_class": "IfcWall", "name": "  ", "container": []})
	assert_str(String(rows[1]["text"])).is_equal(InspectorPanel.NO_VALUE)
	assert_str(String(rows[2]["text"])).is_equal(InspectorPanel.NO_VALUE)


func test_the_inspector_shows_a_picked_products_globalid_class_and_name() -> void:
	var host := Control.new()
	host.theme = load("res://addons/coypu_shell/ui/theme/engineering_theme.tres") as Theme
	host.size = Vector2(360, 1000)
	add_child(host)
	auto_free(host)
	var panel := InspectorPanel.new()
	panel.size = Vector2(360, 1000)
	host.add_child(panel)
	await get_tree().process_frame
	await get_tree().process_frame
	var info := {
		"id": "4f0c1e5a9b2d4c3e8f7a6b5c4d3e2f10", "kind": "models", "source_id": "", "source_name": "Sample bridge model",
		"global_id": "1Abc$Def_ghiJKLmnoPQRS", "ifc_class": "IfcRailing", "name": "Railing 1", "container": ["Sample site", "Sample bridge"],
	}
	Session.select_context_object(info)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(String(panel.subject())).is_equal(String(InspectorPanel.SUBJECT_CONTEXT))
	assert_str(panel.heading().text).is_equal("Model product")
	assert_str((panel.field(&"global_id") as LineEdit).text).is_equal("1Abc$Def_ghiJKLmnoPQRS")
	assert_str((panel.field(&"ifc_class") as Label).text).is_equal("IfcRailing")
	assert_str((panel.field(&"name") as Label).text).is_equal("Railing 1")
	assert_str((panel.field(&"containers") as Label).text).is_equal("Sample site › Sample bridge")
	assert_object(panel.field(&"hide")).is_not_null()
	assert_object(panel.field(&"override_height")).is_null()
	assert_object(panel.field(&"guid")).is_null()
	Session.selection().clear()


func test_a_ray_picks_the_product_of_a_models_tile_by_its_summary() -> void:
	var positions := PackedVector3Array([Vector3(0.0, 0.0, -5.0), Vector3(0.0, 10.0, -5.0), Vector3(10.0, 0.0, -5.0)])
	var normals := PackedVector3Array([Vector3.BACK, Vector3.BACK, Vector3.BACK])
	var spec := {
		"name": "slabs", "material": "ifc_slab", "positions": positions, "normals": normals,
		"indices": PackedInt32Array([0, 1, 2]), "object_ranges": PackedInt32Array([0, 3]),
	}
	var job := {"surfaces": [spec]}
	ContextTile.build_job(job)
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("models", 0, 0, 1, PackedFloat64Array([0.0, 0.0, 0.0]), [{"id": "p", "global_id": "G", "ifc_class": "IfcSlab", "name": "Deck"}])
	tile.set_built(job["built"])
	assert_object(tile.mesh_instance("slabs").material_override).is_same(ContextMaterials.for_key("ifc_slab"))
	var hit := tile.pick(Vector3(2.0, 2.0, 10.0), Vector3.FORWARD)
	assert_dict(hit).is_not_empty()
	assert_int(int(hit["object"])).is_equal(0)
	assert_str(String(tile.object_summary(0)["global_id"])).is_equal("G")

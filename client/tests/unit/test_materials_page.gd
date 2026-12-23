extends GdUnitTestSuite
## T-278 contract item 4: the Materials page, its import dialog with the preview, and "Material…" in the Inspector of an object.

var _calls: Array = []
var _items: Array = []
var _overrides := {}
var _answers := {}  # method -> IpcEnvelope


func before_test() -> void:
	_calls.clear()
	_overrides = {}
	_answers = {}
	_items = [_item("aa", "Stones", ["ballast"]), _item("bb", "Bricks", [])]


func _item(sha: String, title: String, names: Array) -> Dictionary:
	return {"sha256": sha, "name": title, "base_colour": [1.0, 0.5, 0.25], "roughness": 0.8, "metallic": 0.0, "opacity": 1.0, "glow": 0.0,
		"size_m": 1.5, "mapping": "surface", "licence": "CC0-1.0", "source": "drawn here", "images": [], "names": names, "objects": 0}


func _reply(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	return envelope


func _refusal(message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_BAD_PARAMS", "message": message, "key": "", "args": {}}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate(true)])
	await get_tree().process_frame
	if _answers.has(method):
		return _answers[method]
	if method == "material.use":
		if params["sha256"] == null:
			_overrides.erase(params["name"])
		else:
			_overrides[params["name"]] = params["sha256"]
	if method == "material.remove":
		_items = _items.filter(func(item: Dictionary) -> bool: return item["sha256"] != params["sha256"])
	return _reply({"materials": _items, "overrides": _overrides, "names": ["ballast", "concrete"], "revision": _calls.size()})


func _sent(method: String) -> Array:
	return _calls.filter(func(call: Array) -> bool: return call[0] == method).map(func(call: Array) -> Dictionary: return call[1])


func _page() -> MaterialsPage:
	var materials: TexturedMaterials = auto_free(TexturedMaterials.new())
	materials.setup(_fake)
	add_child(materials)
	var tiles: MaterialTiles = auto_free(MaterialTiles.new())
	tiles.set_request(_fake)
	tiles.set_renderer(func(_material: Dictionary) -> Image: return Image.create(8, 8, false, Image.FORMAT_RGB8))
	add_child(tiles)
	var page: MaterialsPage = auto_free(MaterialsPage.new())
	page.size = Vector2(300.0, 700.0)
	add_child(page)
	page.bind(_fake, materials, tiles)
	await materials.refresh()
	return page


# --- the page -----------------------------------------------------------------------------------------------

func test_the_page_shows_a_tile_for_each_material_and_what_the_chosen_one_is() -> void:
	var page := await _page()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(page.grid().get_child_count()).is_equal(2)
	assert_object(page.picture_of("aa").texture).is_not_null()
	page.choose("aa")
	assert_str(page.about_text()).contains("Ballast")
	assert_str(page.about_text()).contains("without images")
	assert_float(page.get_combined_minimum_size().x).is_less_equal(290.0)


func test_use_for_marks_the_names_and_puts_and_takes_the_material() -> void:
	var page := await _page()
	page.choose("bb")
	var menu := page.use_menu()
	assert_int(menu.item_count).is_equal(2)
	assert_bool(menu.is_item_checked(1)).is_false()
	await page.use_for("concrete", true)
	assert_dict(_sent("material.use")[0]).is_equal({"name": "concrete", "sha256": "bb"})
	assert_str(page.chosen()).is_equal("bb")
	assert_bool(page.use_menu().is_item_checked(1)).is_true()
	page.use_menu().index_pressed.emit(1)
	await get_tree().process_frame
	assert_that(_sent("material.use")[1]["sha256"]).is_null()


func test_a_refusal_shows_and_removing_chooses_another() -> void:
	var page := await _page()
	page.choose("aa")
	_answers["material.use"] = _refusal("No such material")
	await page.use_for("concrete", true)
	assert_str(page.message_text()).is_equal("No such material")
	await page.remove_chosen()
	assert_str(page.chosen()).is_equal("bb")
	assert_int(page.grid().get_child_count()).is_equal(1)
	await get_tree().process_frame  # the old tiles are freed


func test_every_offered_name_has_a_label() -> void:
	for material_name: String in ["ballast", "sleeper", "rail", "asphalt", "grass", "gravel", "concrete", "steel", "wood", "galvanised", "cast_iron",
			"bark", "foliage", "top", "slope", "berm", "ditch", "formation", "structure"]:
		assert_str(MaterialsPage.surface_label(material_name)).is_not_empty()
	assert_str(MaterialsPage.surface_label("my_paint")).is_equal("My Paint")


# --- the dialog ---------------------------------------------------------------------------------------------

func _dialog() -> MaterialDialog:
	var dialog: MaterialDialog = auto_free(MaterialDialog.new())
	dialog.requester = _fake
	add_child(dialog)
	return dialog


func _texture_file() -> String:
	var path := create_temp_dir("t278").path_join("wall_color.png")
	Image.create(16, 8, false, Image.FORMAT_RGB8).save_png(path)
	return path


func test_an_image_is_inspected_previewed_and_imported() -> void:
	var path := _texture_file()
	_answers["material.inspect"] = _reply({"name": "wall", "ignored": ["a.png"], "images": [
		{"role": "colour", "file": "wall_color.png", "media_type": "image/png", "width": 16, "height": 8, "bytes": 90}]})
	_answers["material.import"] = _reply({"sha256": "cc", "name": "wall", "stored": true, "revision": 5})
	var dialog := _dialog()
	await dialog.open_import(path)
	assert_str(dialog.name_field().text).is_equal("wall")
	assert_str(dialog.found_text()).contains("16 x 8")
	assert_int((dialog.textures()["colour"] as Texture2D).get_width()).is_equal(16)
	# The mapping and the size show on the preview at once.
	dialog.mapping_option().select(1)
	dialog.mapping_option().item_selected.emit(1)
	dialog.size_field().set_value(2.5)
	dialog.size_field().value_edited.emit(2.5)
	assert_int(dialog.preview().road_material().get_shader_parameter("mapping")).is_equal(TexturedMaterials.SURFACE)
	assert_float(dialog.preview().box_material().get_shader_parameter("size_m")).is_equal_approx(2.5, 1e-6)
	# Without the licence and the source nothing is sent.
	await dialog.save()
	assert_array(_sent("material.import")).is_empty()
	assert_str(dialog.error_text()).is_not_empty()
	dialog.licence_field().text = "CC0-1.0"
	dialog.source_field().text = "drawn here"
	var heard := [""]
	dialog.saved.connect(func(sha: String) -> void: heard[0] = sha)
	await dialog.save()
	var sent: Dictionary = _sent("material.import")[0]
	assert_str(sent["path"]).is_equal(path)
	assert_array([sent["size_m"], sent["mapping"], sent["licence"]]).is_equal([2.5, "surface", "CC0-1.0"])
	assert_str(heard[0]).is_equal("cc")
	assert_bool(dialog.visible).is_false()


func test_an_image_the_backend_refuses_cannot_be_imported() -> void:
	_answers["material.inspect"] = _refusal("wall.png is not a PNG or a JPEG image")
	var dialog := _dialog()
	await dialog.open_import("x/wall.png")
	assert_str(dialog.error_text()).contains("not a PNG")
	assert_bool(dialog.get_ok_button().disabled).is_true()
	await dialog.save()
	assert_array(_sent("material.import")).is_empty()


func test_editing_shows_the_material_and_sends_its_change() -> void:
	_answers["material.set"] = _reply({"sha256": "dd", "revision": 9})
	var dialog := _dialog()
	await dialog.open_edit(_items[0])
	assert_int(dialog.mapping_option().selected).is_equal(1)
	assert_float(dialog.size_field().value()).is_equal(1.5)
	assert_str(dialog.licence_field().text).is_equal("CC0-1.0")
	await dialog.save()
	var sent: Dictionary = _sent("material.set")[0]
	assert_str(sent["sha256"]).is_equal("aa")
	assert_array(sent["base_colour"]).is_equal([1.0, 0.5, 0.25])


# --- the Inspector ------------------------------------------------------------------------------------------

func test_an_object_is_given_a_material_whole_or_by_its_part() -> void:
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	section.bind(_fake)
	add_child(section)
	section.show_object({"id": "o1", "materials": {"steel": "bb"}}, {})
	section.show_materials(_items, PackedStringArray(["concrete", "steel"]))
	var popup := section.material_menu().get_popup()
	assert_str(section.material_menu().text).is_equal("Steel: Bricks")
	assert_int(popup.item_count).is_equal(6)  # as made, two materials, a separator, two parts
	assert_bool(popup.is_item_checked(0)).is_true()
	popup.index_pressed.emit(1)
	var steel := popup.get_item_submenu_node(5)
	assert_bool(steel.is_item_checked(2)).is_true()
	steel.index_pressed.emit(0)
	await get_tree().process_frame
	assert_dict(_sent("object.set_material")[0]).is_equal({"ids": ["o1"], "sha256": "aa", "name": "*"})
	assert_dict(_sent("object.set_material")[1]).is_equal({"ids": ["o1"], "sha256": null, "name": "steel"})


func test_an_object_of_a_project_without_materials_has_no_row() -> void:
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	add_child(section)
	section.show_object({"id": "o1"}, {})
	section.show_materials([], PackedStringArray(["steel"]))
	assert_object(section.material_menu()).is_null()


# --- the layer ----------------------------------------------------------------------------------------------

func _object_layer_fake(method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	var objects := []
	for index in 3:
		objects.append({"id": "o%d" % index, "ref": "r", "flags": [], "parameters": {}, "materials": {"*": "aa"} if index == 1 else {}})
	if method == "object.list":
		return _reply({"objects": objects, "generators": []})
	var envelope := _reply({"revision": 1, "materials": ["steel"], "groups": [{"mesh_key": "pole", "tile": [6, 0], "origin": [3072.0, 0.0, 0.0],
		"first": 0, "count": 3, "object_ids": ["o0", "o1", "o2"]}]})
	if method == "object.mesh":
		envelope.blobs = {"positions": PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.UP]),
			"normals": PackedVector3Array([Vector3.BACK, Vector3.BACK, Vector3.BACK]), "indices": PackedInt32Array([0, 1, 2]),
			"material": PackedByteArray([0, 0])}
	else:
		var rows := PackedFloat32Array()
		for index in 3:
			rows.append_array([1.0, 0.0, 0.0, 5.0 * index, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0])
		envelope.blobs = {"transforms": rows}
	return envelope


func test_the_objects_with_their_own_material_are_a_group_of_their_own() -> void:
	Origin.shift_to(3000.0, 0.0, -2000.0)
	(_items[0] as Dictionary)["objects"] = 1
	await _page()
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	layer.setup(_object_layer_fake, ObjectMeshes.new(_object_layer_fake))
	add_child(layer)
	await layer.refresh()
	for _frame in 6:
		await get_tree().process_frame
	assert_int(layer.group_count()).is_equal(2)
	for group: Dictionary in layer.groups():
		var mesh := (group["node"] as MultiMeshInstance3D).multimesh.mesh
		var own: bool = (group["ids"] as PackedStringArray).has("o1")
		assert_str(mesh.surface_get_material(0).resource_name).is_equal("Textured_Stones" if own else "ObjectMaterial_steel")
	assert_array(Array(layer.material_names_of("o1"))).is_equal(["steel"])
	Origin.shift_to(0.0, 0.0, 0.0)

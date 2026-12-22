extends GdUnitTestSuite
## T-273: the palette of item materials as [ObjectMeshes] builds them (paints, sign faces, metals, glass and lamps), and a text parameter in
## the Inspector's section of a placed object: its field holds the text, and Enter sends it as a text beside the numbers.

const PAINTS := ["white", "black", "red", "blue", "yellow", "green", "orange", "grey", "dark_grey", "brown"]
const LAMPS := ["lamp_red", "lamp_yellow", "lamp_green", "lamp_blue", "lamp_white"]
const PLAIN := ["steel", "concrete", "wood", "bark", "foliage", "insulator", "mesh", "signal_head", "sign_white", "sign_black"]
const ENTRY := {"name": "name_board", "parameters": [
	{"name": "letter_height", "default": 0.2, "dimension": "length", "text": "0.2 m", "max_length": 0},
	{"name": "station_name", "default": 0.0, "dimension": "text", "text": "Praha", "max_length": 12},
]}

var _sent: Array = []


func before_test() -> void:
	_sent.clear()


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append([method, params])
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	return envelope


## One triangle in each of `names`, as an `object.mesh` reply holds them.
func _mesh_of(names: Array) -> ArrayMesh:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"materials": names}
	var positions := PackedVector3Array()
	var normals := PackedVector3Array()
	var indices := PackedInt32Array()
	var material := PackedByteArray()
	material.resize(2 * names.size())
	for i in names.size():
		positions.append_array([Vector3(i, 0, 0), Vector3(i + 1, 0, 0), Vector3(i, 1, 0)])
		normals.append_array([Vector3.BACK, Vector3.BACK, Vector3.BACK])
		indices.append_array([3 * i, 3 * i + 1, 3 * i + 2])
		material.encode_u16(2 * i, i)
	envelope.blobs = {"positions": positions, "normals": normals, "indices": indices, "material": material}
	return ObjectMeshes.new().build(envelope)


func test_a_lamp_glows_in_its_colour_and_a_dark_lamp_does_not() -> void:
	var mesh := _mesh_of(LAMPS + ["lamp_off"])
	for i in LAMPS.size():
		var made := mesh.surface_get_material(i) as StandardMaterial3D
		assert_bool(made.emission_enabled).override_failure_message(LAMPS[i]).is_true()
		assert_object(made.emission).is_equal(ObjectMeshes.COLOURS[LAMPS[i]])
		assert_float(made.emission_energy_multiplier).is_greater(1.0)
	assert_bool((mesh.surface_get_material(LAMPS.size()) as StandardMaterial3D).emission_enabled).is_false()


func test_glass_is_see_through_and_a_paint_is_not() -> void:
	var mesh := _mesh_of(["glass", "paint_red"])
	assert_int((mesh.surface_get_material(0) as StandardMaterial3D).transparency).is_equal(BaseMaterial3D.TRANSPARENCY_ALPHA)
	assert_int((mesh.surface_get_material(1) as StandardMaterial3D).transparency).is_equal(BaseMaterial3D.TRANSPARENCY_DISABLED)


func test_no_paint_draws_the_default_grey_and_a_metal_shines() -> void:
	for paint: String in PAINTS:
		assert_bool(ObjectMeshes.COLOURS.has("paint_" + paint)).override_failure_message(paint).is_true()
	var mesh := _mesh_of(["aluminium", "paint_white"])
	assert_float((mesh.surface_get_material(0) as StandardMaterial3D).metallic).is_greater(0.0)
	assert_float((mesh.surface_get_material(1) as StandardMaterial3D).metallic).is_equal(0.0)


func test_the_names_from_before_keep_their_matt_look() -> void:
	var mesh := _mesh_of(PLAIN)
	for i in PLAIN.size():
		var made := mesh.surface_get_material(i) as StandardMaterial3D
		assert_float(made.roughness).override_failure_message(PLAIN[i]).is_equal_approx(0.85, 1e-6)
		assert_float(made.metallic).is_equal(0.0)
		assert_bool(made.emission_enabled).is_false()


func test_a_text_parameter_has_a_text_field_and_is_sent_as_a_text() -> void:
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	add_child(section)
	section.bind(Callable(self, "_send"))
	section.show_object({"id": "o", "name": "Board", "parameters": {"station_name": "Kolín"}}, ENTRY)
	var field := section.field("parameter.station_name")
	assert_str(field.text).is_equal("Kolín")
	assert_int(field.max_length).is_equal(12)
	assert_bool(field is NumberField).is_false()
	field.text_submitted.emit("Brno 2")
	section.field("parameter.letter_height").text = "0.3"
	await section.commit("parameter.letter_height", 0.3)
	assert_array(_sent).has_size(2)
	assert_dict(_sent[0][1]["parameters"]).is_equal({"letter_height": 0.2, "station_name": "Brno 2"})
	assert_dict(_sent[1][1]["parameters"]).is_equal({"letter_height": 0.3, "station_name": "Kolín"})


func test_an_object_without_a_text_of_its_own_shows_the_definitions() -> void:
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	add_child(section)
	section.show_object({"id": "o", "name": "Board", "parameters": {}}, ENTRY)
	assert_str(section.field("parameter.station_name").text).is_equal("Praha")
	assert_bool(section._overrides(ENTRY["parameters"][1])).is_false()

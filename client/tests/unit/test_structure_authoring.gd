extends GdUnitTestSuite
## Structures authored from the app (T-257): the Structure tool's card shows the chosen family's parameters and the placement carries
## them; a wall's side comes from the click's side of the track unless the user chose one, also after a shift of the render origin;
## Edit on an Inspector row opens the structure's range and parameters, shows the edit's ghost through `structure.preview` and sends one
## `structure.set` on Apply; a family file goes through `catalogue.import` and is listed under Imported; the regions panel sends a
## region's parameter overrides, an empty field inheriting.
##
## The track is a straight synthetic one along Godot x (east), from station 1000 at x = 0, one row a metre. Replies are fakes.

const _SIZE := Vector2i(800, 600)
const _START := 1000.0
const _ROWS := 601
const _DESIGN := "design-s"
const _WALL := "1111111111111111111111111111111111111111111111111111111111111111"
const _BRIDGE := "2222222222222222222222222222222222222222222222222222222222222222"
const _IMPORTED := "3333333333333333333333333333333333333333333333333333333333333333"
const _REF := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
## A shift of the render origin of kilometres, as a long line gives (T-233).
const _SHIFT := Vector3(4000.0, 0.0, -3000.0)

var _sent: Array[Dictionary] = []
var _replies: Dictionary = {}
var _families: Array = []
var _rows: Array = []
var _saved_tables: Variant
var _saved_alignments: Array[Dictionary] = []


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_families = [_wall_family(), _bridge_family()]
	_rows = []
	_saved_tables = Session.get("_alignment_tables")
	Session.set("_alignment_tables", {_DESIGN: {"spacing_m": StructureEditor.TABLE_SPACING_M, "table": _table()}})
	_saved_alignments = Session._alignments.duplicate()
	var alignments: Array[Dictionary] = [
		{"alignment_id": _DESIGN, "name": "Design", "mode": "heavy_rail", "design": true, "source_alignment_id": null},
	]
	Session._alignments = alignments


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.set("_alignment_tables", _saved_tables)
	Session._alignments = _saved_alignments


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if _replies.has(method):
		var reply: Variant = _replies[method]
		return reply.call(params) if reply is Callable else reply
	if method == "structure.list":
		return _envelope("res", {"structures": _rows, "families": _families})
	return _envelope("res", {})


func _envelope(type: String, result: Dictionary, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _sent_of(method: String) -> Array[Dictionary]:
	return _sent.filter(func(item: Dictionary) -> bool: return item["method"] == method)


func _table() -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	for i in _ROWS:
		stations.append(_START + float(i))
		positions.append(Vector3(float(i), 0.0, 0.0))
	var envelope := _envelope("res", {
		"alignment_id": _DESIGN, "row_count": _ROWS, "station_start": _START, "station_end": _START + float(_ROWS - 1),
	})
	envelope.blobs = {"station": stations, "position": positions}
	return AlignmentTable.from_envelope(envelope)


static func _spec(name: String, default: float, unit: String, low: Variant = null, high: Variant = null, choices: Array = []) -> Dictionary:
	return {"name": name, "default": default, "unit": unit, "low": low, "high": high, "strict": low != null and choices.is_empty(),
		"whole": false, "choices": choices}


static func _wall_family() -> Dictionary:
	return {"name": "noise_wall_3m", "sha256": _WALL, "kind": "wall", "form": "noise", "source": "builtin", "modes": ["heavy_rail"],
		"parameters": {"side": 1.0, "height_m": 3.0, "offset_m": 4.0},
		"specs": [_spec("height_m", 3.0, "m", 0.0), _spec("offset_m", 4.0, "m", 0.0), _spec("side", 1.0, "", null, null, [-1.0, 1.0])]}


static func _bridge_family() -> Dictionary:
	return {"name": "bridge_beam_spans_max30", "sha256": _BRIDGE, "kind": "bridge", "form": "bridge", "source": "builtin",
		"modes": ["heavy_rail"], "parameters": {"max_span_m": 30.0, "max_spans": 20.0},
		"specs": [_spec("max_span_m", 30.0, "m", 0.0), _spec("max_spans", 20.0, "", 1.0)]}


## An editor with no shell on a 3D view whose camera stands 100 m above `x` (render metres), looking straight down: screen up is
## north, the left of the eastward track.
func _editor(x: float = 300.0) -> StructureEditor:
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(x, 100.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var editor := StructureEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, world, null)
	editor.set_request_override(Callable(self, "_fake"))
	editor.tool().setup(Callable(self, "_fake"), func() -> Camera3D: return camera)
	return editor


# --- the parameter form ----------------------------------------------------------------------------------------------


func test_the_form_shows_each_parameter_with_its_unit_and_range_and_gives_only_the_changed_ones() -> void:
	var form := StructureParameterForm.new()
	add_child(form)
	auto_free(form)
	form.show_specs((_wall_family()["specs"] as Array), {"offset_m": 5.0})
	var height := form.field("height_m") as NumberField
	assert_object(height).is_not_null()
	assert_float(height.value()).is_equal(3.0)
	assert_float(height.minimum).is_equal(0.0)
	assert_bool(height.minimum_exclusive).is_true()
	assert_str(height.tooltip_text).contains("3")
	assert_str((form.get_node("Rows/Param_height_m").get_child(2) as Label).text).is_equal(tr("m"))
	assert_dict(form.overrides()).is_equal({"offset_m": 5.0})
	height.value_edited.emit(4.5)
	assert_dict(form.overrides()).is_equal({"offset_m": 5.0, "height_m": 4.5})
	var side := form.field("side") as OptionButton
	assert_int(side.item_count).is_equal(2)  # Right, Left: no "From the click" outside the tool
	assert_str(side.get_item_text(side.selected)).is_equal(tr("Left"))


func test_a_side_left_to_the_click_is_no_override_until_the_user_chooses_one() -> void:
	var form := StructureParameterForm.new()
	add_child(form)
	auto_free(form)
	form.show_specs((_wall_family()["specs"] as Array), {}, true)
	assert_bool(form.side_from_click()).is_true()
	assert_dict(form.overrides()).is_empty()
	var side := form.field("side") as OptionButton
	for index in side.item_count:
		if side.get_item_text(index) == tr("Right"):
			side.select(index)
			side.item_selected.emit(index)
	assert_bool(form.side_from_click()).is_false()
	assert_dict(form.overrides()).is_equal({"side": -1.0})
	side.select(0)  # back to "From the click": the Right chosen before is no override any more
	side.item_selected.emit(0)
	assert_bool(form.side_from_click()).is_true()
	assert_dict(form.overrides()).is_empty()


# --- the side of the click -------------------------------------------------------------------------------------------


func test_the_side_of_a_ray_is_left_or_right_of_the_track_direction() -> void:
	var stations := PackedFloat64Array([0.0, 10.0, 20.0])
	var east := PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(10.0, 0.0, 0.0), Vector3(20.0, 0.0, 0.0)])
	# Godot z is south: a ray down onto z = -3 lands north of an eastward track, on its left.
	assert_float(StructureTool.side_of(stations, east, 5.0, Vector3(5.0, 50.0, -3.0), Vector3.DOWN)).is_equal(1.0)
	assert_float(StructureTool.side_of(stations, east, 5.0, Vector3(5.0, 50.0, 3.0), Vector3.DOWN)).is_equal(-1.0)
	assert_float(StructureTool.side_of(stations, east, 5.0, Vector3(5.0, 50.0, 0.0), Vector3.DOWN)).is_equal(0.0)
	var west := PackedVector3Array([Vector3(20.0, 0.0, 0.0), Vector3(10.0, 0.0, 0.0), Vector3(0.0, 0.0, 0.0)])
	assert_float(StructureTool.side_of(stations, west, 5.0, Vector3(15.0, 50.0, -3.0), Vector3.DOWN)).is_equal(-1.0)


## Acceptance criterion 1, the client's half: a click right of the track places the wall with side -1, a click left with side 1, the
## same after a shift of the render origin by kilometres.
func test_a_click_right_of_the_track_places_the_wall_on_the_right_also_after_a_shift_of_the_render_origin() -> void:
	for shift: Vector3 in [Vector3.ZERO, _SHIFT]:
		for case: Array in [[Vector2(0.0, 12.0), -1.0], [Vector2(0.0, -12.0), 1.0]]:
			_sent.clear()
			Origin.shift_to(shift.x, shift.y, shift.z)
			var editor := _editor(300.0 - shift.x)
			var camera := editor.tool().get_viewport().get_camera_3d()
			camera.position.z = -shift.z
			await editor.refresh()
			assert_bool(await editor.start(_WALL, _DESIGN)).is_true()
			assert_bool(editor.card_shown()).is_true()
			await get_tree().process_frame
			var centre := Vector2(_SIZE) * 0.5
			var first := editor.tool().pick_at(centre + (case[0] as Vector2))
			assert_float(first.x).append_failure_message("shift %s: the click missed the track" % shift).is_equal(1300.0)
			assert_float(first.y).append_failure_message("shift %s" % shift).is_equal(float(case[1]))
			_replies["structure.place"] = _envelope("res", {"structure_id": "w1", "guid": "g", "revision": 2})
			await editor.tool().click_station(first.x, first.y)
			await editor.tool().click_station(1400.0, -float(case[1]))  # the second click's side does not count
			var places := _sent_of("structure.place")
			assert_int(places.size()).is_equal(1)
			assert_dict(places[0]["params"]).is_equal({
				"alignment_id": _DESIGN, "family": _WALL, "s_from": 1300.0, "s_to": 1400.0, "parameters": {"side": float(case[1])},
			})
			assert_bool(editor.card_shown()).is_false()


func test_a_side_and_a_height_the_user_chose_go_with_the_previews_and_the_placement() -> void:
	var editor := _editor()
	await editor.refresh()
	await editor.start(_WALL, _DESIGN)
	var form := editor.parameter_form()
	(form.field("height_m") as NumberField).value_edited.emit(4.0)
	var side := form.field("side") as OptionButton
	for index in side.item_count:
		if side.get_item_text(index) == tr("Right"):
			side.select(index)
			side.item_selected.emit(index)
	_replies["structure.place"] = _envelope("res", {"structure_id": "w1", "guid": "g", "revision": 2})
	await editor.tool().click_station(1100.0, 1.0)  # a click on the left: the chosen side wins
	await editor.tool().hover_station(1200.0)
	var previews := _sent_of("structure.preview")
	assert_int(previews.size()).is_greater_equal(1)
	assert_dict(previews[previews.size() - 1]["params"]["parameters"]).is_equal({"height_m": 4.0, "side": -1.0})
	await editor.tool().click_station(1200.0, 1.0)
	var places := _sent_of("structure.place")
	assert_dict(places[0]["params"]["parameters"]).is_equal({"height_m": 4.0, "side": -1.0})


func test_a_family_without_changes_places_with_no_parameters() -> void:
	var editor := _editor()
	await editor.refresh()
	await editor.start(_BRIDGE, _DESIGN)
	_replies["structure.place"] = _envelope("res", {"structure_id": "b1", "guid": "g", "revision": 2})
	await editor.tool().click_station(1100.0, -1.0)
	await editor.tool().click_station(1300.0)
	assert_bool((_sent_of("structure.place")[0]["params"] as Dictionary).has("parameters")).is_false()


# --- editing a placed structure ----------------------------------------------------------------------------------------


func _bridge_row() -> Dictionary:
	return {"id": "s1", "guid": "g1", "name": "Bridge 1", "kind": "bridge", "alignment_id": _DESIGN, "s_from": 1100.0, "s_to": 1400.0,
		"family": _BRIDGE, "family_name": "bridge_beam_spans_max30", "parameters": {}, "flags": []}


## Acceptance criterion 2, the client's half: Edit opens the bridge's range and parameters; a new end and a new longest span show as
## the ghost through `structure.preview`; Apply sends them in one `structure.set` and closes the edit.
func test_editing_a_bridges_end_and_longest_span_previews_the_edit_and_applies_it_in_one_set() -> void:
	_rows = [_bridge_row()]
	var editor := _editor()
	var section := StructureInspectorSection.new()
	add_child(section)
	auto_free(section)
	editor.attach_section(section, _DESIGN)
	await editor.refresh()
	assert_object(section.edit_button("s1")).is_not_null()
	section.edit_button("s1").pressed.emit()
	for i in 4:
		await get_tree().process_frame
	assert_str(editor.editing()).is_equal("s1")
	assert_bool(editor.tool().is_editing()).is_true()
	var form := section.edit_form()
	assert_bool(form.visible).is_true()
	assert_float(form.from_field().value()).is_equal(1100.0)
	assert_float(form.to_field().value()).is_equal(1400.0)
	_sent.clear()
	form.to_field().set_value(1450.4)
	form.to_field().value_edited.emit(1450.4)
	(form.parameters().field("max_span_m") as NumberField).value_edited.emit(25.0)
	for i in 6:
		await get_tree().process_frame
	var previews := _sent_of("structure.preview")
	assert_int(previews.size()).is_greater_equal(1)
	var last: Dictionary = previews[previews.size() - 1]["params"]
	assert_float(float(last["s_from"])).is_equal(1100.0)
	assert_float(float(last["s_to"])).is_equal(1450.0)
	assert_dict(last["parameters"]).is_equal({"max_span_m": 25.0})
	assert_str(String(last["family"])).is_equal(_BRIDGE)
	_replies["structure.set"] = _envelope("res", {"id": "s1", "revision": 5})
	form.apply_button().pressed.emit()
	for i in 4:
		await get_tree().process_frame
	var sets := _sent_of("structure.set")
	assert_int(sets.size()).is_equal(1)
	assert_dict(sets[0]["params"]).is_equal({"id": "s1", "s_from": 1100.0, "s_to": 1450.0, "parameters": {"max_span_m": 25.0}})
	assert_str(editor.editing()).is_empty()
	assert_bool(editor.tool().is_active()).is_false()
	assert_bool(form.visible).is_false()


func test_a_refused_edit_keeps_the_form_open_with_the_backends_sentence() -> void:
	_rows = [_bridge_row()]
	var editor := _editor()
	var section := StructureInspectorSection.new()
	add_child(section)
	auto_free(section)
	editor.attach_section(section, _DESIGN)
	await editor.refresh()
	await editor.edit_structure("s1")
	_replies["structure.set"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "the range must be longer than 20 m"})
	await editor.apply_edit(1100.0, 1110.0, {})
	assert_str(editor.editing()).is_equal("s1")
	assert_bool(section.edit_form().visible).is_true()
	assert_str(section.edit_form().error_text()).contains("20 m")


func test_escape_during_an_edit_closes_it_and_sends_nothing() -> void:
	_rows = [_bridge_row()]
	var editor := _editor()
	var section := StructureInspectorSection.new()
	add_child(section)
	auto_free(section)
	editor.attach_section(section, _DESIGN)
	await editor.refresh()
	await editor.edit_structure("s1")
	var key := InputEventKey.new()
	key.keycode = KEY_ESCAPE
	key.pressed = true
	editor.tool()._input(key)
	assert_str(editor.editing()).is_empty()
	assert_bool(section.edit_form().visible).is_false()
	assert_int(_sent_of("structure.set").size()).is_equal(0)


# --- family import ---------------------------------------------------------------------------------------------------


## Acceptance criterion 7, the client's half: an imported family is listed under Imported in the family menu and places.
func test_an_imported_family_is_listed_under_imported_and_places() -> void:
	var editor := _editor()
	_replies["catalogue.import"] = func(_params: Dictionary) -> IpcEnvelope:
		var imported := _wall_family()
		imported["name"] = "noise_wall_synthetic_4m"
		imported["sha256"] = _IMPORTED
		imported["source"] = "project"
		_families.append(imported)
		return _envelope("res", {"name": "noise_wall_synthetic_4m", "definition": "structure", "sha256": _IMPORTED, "revision": 3})
	var messages: Array[String] = []
	editor.family_imported.connect(func(message: String) -> void: messages.append(message))
	await editor.import_family_text("schema: coypu/structure/1\nname: noise_wall_synthetic_4m\n")
	assert_array(messages).contains_exactly([""])
	assert_str(String(_sent_of("catalogue.import")[0]["params"]["text"])).contains("noise_wall_synthetic_4m")
	var groups := StructureEditor.menu_groups(editor.families(), "heavy_rail")
	assert_array((groups[1] as Array).map(func(f: Dictionary) -> String: return String(f["name"]))).contains_exactly(["noise_wall_synthetic_4m"])
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _DESIGN)
	await editor.open_family_menu()
	var menu := editor.family_menu()
	menu.hide()
	var texts: Array[String] = []
	for index in menu.item_count:
		texts.append(menu.get_item_text(index))
	var heading := texts.find(tr("Imported"))
	assert_int(heading).append_failure_message("menu: %s" % [texts]).is_greater(0)
	assert_bool(menu.is_item_separator(heading)).is_true()
	assert_str(texts[heading + 1]).contains("noise_wall_synthetic_4m")
	assert_str(texts[texts.size() - 1]).is_equal(tr("Import family…"))
	_replies["structure.place"] = _envelope("res", {"structure_id": "w2", "guid": "g", "revision": 4})
	menu.id_pressed.emit(menu.get_item_id(heading + 1))
	for i in 4:
		await get_tree().process_frame
	assert_str(editor.tool().family()).is_equal(_IMPORTED)
	await editor.tool().click_station(1100.0, -1.0)
	await editor.tool().click_station(1200.0)
	var places := _sent_of("structure.place")
	assert_int(places.size()).is_equal(1)
	assert_str(String(places[0]["params"]["family"])).is_equal(_IMPORTED)
	Session.selection().select(SelectionState.KIND_NONE, "")


func test_a_refused_family_file_shows_the_backends_sentence() -> void:
	var editor := _editor()
	_replies["catalogue.import"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "key": "structure.form", "message": "the form is not one of the kind's"})
	var messages: Array[String] = []
	editor.family_imported.connect(func(message: String) -> void: messages.append(message))
	await editor.import_family_text("schema: coypu/structure/1\n")
	assert_int(messages.size()).is_equal(1)
	assert_str(messages[0]).is_not_empty()


# --- region overrides ------------------------------------------------------------------------------------------------


func _regions_panel(overrides: Dictionary = {}) -> SectionRegionsPanel:
	var panel := SectionRegionsPanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_request(Callable(self, "_fake"))
	var region := {"station_from": 0.0, "station_to": 1000.0, "section_ref": _REF, "bindings": {}, "parameter_overrides": overrides,
		"transition_m": 0.0}
	var sections := [{"name": "single", "source": "builtin", "section_ref": _REF, "title": "Single", "mode": "heavy_rail", "roles": [],
		"parameters": ["cut_slope", "fill_slope", "berm_every"]}]
	panel.show_regions("design-e", [region], sections, [], Vector2(0.0, 1000.0))
	return panel


## Acceptance criterion 5, the client's half: a field per parameter of the region's section, empty ("inherit") by default; a typed
## expression is sent as the region's override with the whole list, and clearing the field sends the region without it.
func test_a_regions_parameter_override_is_sent_with_section_assign_and_an_empty_field_inherits() -> void:
	_replies["section.assign"] = func(params: Dictionary) -> IpcEnvelope: return _envelope("res", {"regions": params["regions"]})
	var panel := _regions_panel()
	assert_object(panel.override_field(0, "cut_slope")).is_null()  # closed until asked for
	panel.set_overrides_open(0, true)
	for name: String in ["cut_slope", "fill_slope", "berm_every"]:
		var field := panel.override_field(0, name)
		assert_object(field).append_failure_message(name).is_not_null()
		assert_str(field.text).is_empty()
		assert_str(field.placeholder_text).is_equal(tr("inherit"))
	var field := panel.override_field(0, "cut_slope")
	field.text = "1:2"
	field.text_submitted.emit("1:2")
	for i in 4:
		await get_tree().process_frame
	var assigns := _sent_of("section.assign")
	assert_int(assigns.size()).is_equal(1)
	var sent: Dictionary = (assigns[0]["params"]["regions"] as Array)[0]
	assert_dict(sent["parameter_overrides"]).is_equal({"cut_slope": "1:2"})
	assert_str(String(sent["section_ref"])).is_equal(_REF)
	assert_str(panel.override_field(0, "cut_slope").text).is_equal("1:2")
	await panel.set_override(0, "cut_slope", "")
	assigns = _sent_of("section.assign")
	assert_int(assigns.size()).is_equal(2)
	assert_dict(((assigns[1]["params"]["regions"] as Array)[0] as Dictionary)["parameter_overrides"]).is_empty()


func test_an_unchanged_override_sends_nothing() -> void:
	var panel := _regions_panel({"fill_slope": "1:2"})
	assert_object(await panel.set_override(0, "fill_slope", " 1:2 ")).is_null()
	assert_object(await panel.set_override(0, "cut_slope", "")).is_null()
	assert_int(_sent_of("section.assign").size()).is_equal(0)
	assert_array(SectionRegionsPanel.with_override([], 0, "cut_slope", "1:2")).is_empty()

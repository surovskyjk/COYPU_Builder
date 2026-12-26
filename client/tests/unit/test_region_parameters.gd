extends GdUnitTestSuite
## The section editor along the track (T-321, contracts 1 to 5) with a stand-in backend: where a value comes from, the table and its graph,
## *Change from here to there*, the groups and the search, and the ballast bed at a glance. Every edit is one `section.assign` of the
## whole list, and no parameter is ever sent both as an override and as a table.

const REF := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const DESIGN := "design-e"
const START := 1000.0
const END := 2000.0

var _calls: Array = []
var _replies: Dictionary = {}
var _gate_open := true
var _more := 0


func before_test() -> void:
	_calls = []
	_replies = {}
	_gate_open = true
	_more = 0


static func values() -> Array:
	return [
		{"name": "sleeper_type", "expression": "concrete_mono", "value": 0.0, "unit": ""},
		{"name": "cut_slope", "expression": "1:1.5", "value": 1.0 / 1.5, "unit": ""},
		{"name": "crossfall", "expression": "5 %", "value": 0.05, "unit": ""},
		{"name": "ballast_crown", "expression": "1.7 m", "value": 1.7, "unit": "m"},
		{"name": "ballast_toe", "expression": "ballast_crown * 2", "value": 3.4, "unit": "m"},
		{"name": "welded_rail", "expression": "1", "value": 1.0, "unit": ""},
		{"name": "track_spacing", "expression": "4 m", "value": 4.0, "unit": "m"},
		{"name": "bed_split", "expression": "if track_spacing > common_bed_to then 1 else 0", "value": 0.0, "unit": ""},
		{"name": "my_own_value", "expression": "3 m", "value": 3.0, "unit": "m"},
	]


static func names() -> Array:
	return values().map(func(row: Dictionary) -> String: return String(row["name"]))


func _more_values() -> Array:
	return range(_more).map(func(index: int) -> Dictionary: return {"name": "width_%d" % index, "expression": "1 m", "value": 1.0, "unit": "m"})


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate(true)])
	while not _gate_open:
		await get_tree().process_frame
	if _replies.has(method):
		return (_replies[method] as Callable).call(params) as IpcEnvelope
	match method:
		"section.get_text":
			return ChecksFakes.envelope("res", {"section_ref": REF, "parameters": values() + _more_values()})
		"section.assign":
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 2, "regions": params["regions"], "notes": []})
		"corridor.section":
			return ChecksFakes.envelope("res", {"parameters": {"bed_split": 0.0, "welded_rail": 1.0}, "curve_radius_m": 0.0})
	return ChecksFakes.envelope("res", {})


func _panel(region: Dictionary = {}, cursor: float = 1200.0) -> SectionRegionsPanel:
	var panel := SectionRegionsPanel.new()
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(300.0, 800.0)
	panel.set_request(_request)
	var held := {"station_from": START, "station_to": END, "section_ref": REF, "bindings": {}, "parameter_overrides": {}, "transition_m": 0.0}
	held.merge(region, true)
	var sections := [{"name": "double", "source": "project", "section_ref": REF, "title": "Double", "mode": "heavy_rail", "roles": [],
		"parameters": names() + _more_values().map(func(row: Dictionary) -> String: return row["name"]), "sources": {"ballast_crown": {"ref": "Document 7 (2020) art. 4.2", "typical": false, "note": ""}}}]
	panel.set_curves([{"ts_m": 1300.0, "sc_m": 1350.0, "cs_m": 1450.0, "st_m": 1500.0, "radius": 350.0}])
	panel.show_regions(DESIGN, [held], sections, [], Vector2(START, END), cursor)
	panel.set_overrides_open(0, true)
	return panel


func _sent() -> Array:
	return _calls.filter(func(call: Array) -> bool: return call[0] == "section.assign")


func _last_region() -> Dictionary:
	return (_sent()[-1][1]["regions"] as Array)[0]


func _drawn() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


static func table(pairs: Array) -> Array:
	return pairs.map(func(pair: Array) -> Dictionary: return {"station": pair[0], "value": pair[1]})


func _click(control: Control, at: Vector2, pressed: bool, double := false) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.position = at
	event.pressed = pressed
	event.double_click = double
	control.gui_input.emit(event)
	control._gui_input(event)


func _move(control: Control, at: Vector2) -> void:
	var event := InputEventMouseMotion.new()
	event.position = at
	control._gui_input(event)


# --- contract 1: three ways for one value -------------------------------------------------------------------------

## The three ways replace each other, each in one `section.assign`, and a parameter is never an override and a table at once.
func test_a_value_goes_from_the_section_to_the_region_to_a_table_and_back() -> void:
	var panel := _panel()
	var rows := panel.parameters_node(0)
	assert_int(rows.mode_of("ballast_crown")).is_equal(RegionParameters.Mode.SECTION)
	assert_str((rows.row("ballast_crown").get_node("Row/Expression") as LineEdit).placeholder_text).is_equal("1.7 m")
	rows.choose("ballast_crown", RegionParameters.Mode.SAME)
	assert_int(_sent().size()).is_equal(1)
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"ballast_crown": "1.7 m"})
	await _drawn()
	panel.parameters_node(0).choose("ballast_crown", RegionParameters.Mode.ALONG)
	assert_int(_sent().size()).is_equal(2)
	assert_dict(_last_region()["parameter_overrides"]).is_empty()
	assert_dict(_last_region()["parameter_profiles"]).is_equal({"ballast_crown": table([[1200.0, "1.7 m"]])})
	await _drawn()
	assert_object(panel.parameters_node(0).editor("ballast_crown")).append_failure_message("the table opens at once").is_not_null()
	panel.parameters_node(0).choose("ballast_crown", RegionParameters.Mode.SECTION)
	assert_int(_sent().size()).is_equal(3)
	assert_dict(_last_region()["parameter_overrides"]).is_empty()
	assert_bool(_last_region().has("parameter_profiles")).is_false()


## A name such as a sleeper type cannot change gradually, so its menu offers neither the table nor the command.
func test_a_parameter_that_names_a_type_offers_no_table() -> void:
	var rows := _panel().parameters_node(0)
	assert_int(rows.menu("sleeper_type").get_popup().item_count).is_equal(2)
	assert_int(rows.menu("ballast_crown").get_popup().item_count).is_equal(5)
	assert_int(rows.menu("track_spacing").get_popup().item_count).append_failure_message("the second track sets the spacing").is_equal(2)
	assert_str((rows.row("sleeper_type").get_node("Row/Expression") as LineEdit).placeholder_text).is_equal("concrete_mono")


## A table's station and value are typed in its fields; the cross deletes a point, and without points the value is the section's again.
func test_the_table_adds_edits_and_deletes_points() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}})
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	var editor := panel.parameters_node(0).editor("ballast_crown")
	panel.set_cursor(1215.4)
	editor.add_at_cursor()
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(table([[1200.0, "1.7 m"], [1215.0, "1.725 m"], [1230.0, "1.75 m"]]))
	await _drawn()
	editor = panel.parameters_node(0).editor("ballast_crown")
	editor.value_field(1).text = "1,8 m"
	editor.value_field(1).text_submitted.emit("1,8 m")
	assert_str(String(_last_region()["parameter_profiles"]["ballast_crown"][1]["value"])).is_equal("1.8 m")
	await _drawn()
	editor = panel.parameters_node(0).editor("ballast_crown")
	editor.station_field(1).text = "km 1.240"
	editor.station_field(1).text_changed.emit("km 1.240")
	editor.station_field(1).text_submitted.emit("km 1.240")
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(table([[1200.0, "1.7 m"], [1230.0, "1.75 m"], [1240.0, "1.8 m"]]))
	assert_int(_sent().size()).append_failure_message("one change is one entry").is_equal(3)
	for left in [2, 1, 0]:
		await _drawn()
		panel.parameters_node(0).editor("ballast_crown").remove_point(0)
		assert_int((SectionValues.profiles_of(_last_region()).get("ballast_crown", []) as Array).size()).is_equal(left)


## Typing a station and then a value of one point is one change: the focus going from the one field to the other sends nothing.
func test_leaving_a_station_for_its_value_sends_nothing_yet() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}})
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	var editor := panel.parameters_node(0).editor("ballast_crown")
	editor.station_field(1).grab_focus()
	editor.station_field(1).text = "1250"
	editor.station_field(1).text_changed.emit("1250")
	editor.value_field(1).grab_focus()
	await _drawn()
	assert_array(_sent()).is_empty()
	editor.value_field(1).text = "1.9 m"
	editor.value_field(1).text_submitted.emit("1.9 m")
	assert_int(_sent().size()).is_equal(1)
	assert_dict(_last_region()["parameter_profiles"]["ballast_crown"][1]).is_equal({"station": 1250.0, "value": "1.9 m"})


## What was typed is finished before a command that follows it: the point takes the typed value, and the command is done on that table.
func test_a_command_right_after_typing_loses_nothing() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}}, 1215.0)
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	var type := func(index: int, text: String) -> void:
		var field := panel.parameters_node(0).editor("ballast_crown").value_field(index)
		field.grab_focus()
		field.text = text
	type.call(1, "1.9 m")
	(panel.parameters_node(0).editor("ballast_crown").find_child("AtCursor", true, false) as Button).pressed.emit()
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(table([[1200.0, "1.7 m"], [1215.0, "1.8 m"], [1230.0, "1.9 m"]]))
	await _drawn()
	type.call(0, "1.6 m")
	panel.parameters_node(0).editor("ballast_crown").delete_button(1).pressed.emit()
	await _drawn()
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(table([[1200.0, "1.6 m"], [1230.0, "1.9 m"]]))
	type.call(1, "2 m")
	panel.parameters_node(0).glance(SectionParameterGroups.TWO_TRACKS).part_button().pressed.emit()
	await _drawn()
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(table([[1200.0, "1.6 m"], [1230.0, "2 m"]]))
	assert_array(_last_region()["parameter_profiles"]["bed_split"]).is_not_empty()


## While one edit is under way the next ones wait, and each is made on what the one before left; typing goes on in the rows meanwhile.
func test_edits_wait_for_each_other() -> void:
	var panel := _panel()
	await _drawn()
	_gate_open = false
	panel.set_override(0, "ballast_crown", "1.8 m")
	panel.set_override(0, "cut_slope", "1:2")
	panel.set_override(0, "crossfall", "4 %")
	assert_array(_calls.filter(func(call: Array) -> bool: return call[0] == "design.get")).append_failure_message("only the first one began").has_size(1)
	assert_array(_sent()).is_empty()
	_gate_open = true
	for i in 20:
		await get_tree().process_frame
	assert_int(_sent().size()).is_equal(3)
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"ballast_crown": "1.8 m", "cut_slope": "1:2", "crossfall": "4 %"})


## An undo or another connection changes the regions: an edit made before they are read again waits, and writes nothing old back.
func test_an_edit_after_an_undo_is_made_on_what_the_undo_left() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}})
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	panel.mark_stale()
	panel.set_override(0, "cut_slope", "1:2")
	panel.parameters_node(0).editor("ballast_crown").set_point(1, 1230.0, "1.8 m")
	assert_array(_sent()).append_failure_message("the regions are not read again yet").is_empty()
	var undone: Dictionary = panel.regions()[0].duplicate(true)
	undone["parameter_profiles"] = {"ballast_crown": table([[1200.0, "1.7 m"]])}
	panel.refresh({"revision": 7, "section_regions": [undone]})
	await _drawn()
	assert_int(_sent().size()).append_failure_message("the point typed is gone with the undo: nothing to change").is_equal(1)
	assert_dict(_last_region()["parameter_profiles"]).is_equal({"ballast_crown": table([[1200.0, "1.7 m"]])})
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"cut_slope": "1:2"})
	assert_array(panel.parameters_node(0).editor("ballast_crown").points()).is_equal(table([[1200.0, "1.7 m"]]))
	# an answer older than the edit's own reply is left out
	panel._revision = 9
	panel.mark_stale()
	panel.refresh({"revision": 8, "section_regions": []})
	assert_int(panel.regions().size()).is_equal(1)


## A region that was cut meanwhile is not written to: the panel says so.
func test_an_edit_of_a_region_that_is_gone_writes_nothing() -> void:
	var panel := _panel()
	panel.mark_stale()
	panel.set_override(0, "cut_slope", "1:2")
	panel.refresh({"revision": 7, "section_regions": SectionRegionsPanel.split(panel.regions(), 0, 1500.0)})
	await _drawn()
	assert_array(_sent()).is_empty()
	assert_str(panel.error_text()).contains("nothing was changed")
	assert_int(panel.regions().size()).is_equal(2)


## An edit changes its own row only: the others stay the same controls, the focus where it was, and Enter goes on in the table.
func test_an_edit_keeps_the_rows_and_the_focus() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"], [1260.0, "1.8 m"]])}})
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	await _drawn()
	var rows := panel.parameters_node(0)
	var other := rows.row("cut_slope")
	var editor := rows.editor("ballast_crown")
	var field := editor.value_field(1)
	field.grab_focus()
	field.text = "1.76 m"
	field.text_submitted.emit("1.76 m")
	await _drawn()
	assert_int(_sent().size()).is_equal(1)
	assert_object(panel.parameters_node(0)).is_same(rows)
	assert_object(rows.row("cut_slope")).is_same(other)
	assert_object(rows.editor("ballast_crown")).is_same(editor)
	assert_object(editor.value_field(1)).is_same(field)
	assert_bool(editor.station_field(2).has_focus()).append_failure_message("Enter goes on to the next field").is_true()
	assert_str(editor.station_field(2).get_selected_text()).is_equal(editor.station_field(2).text)
	# a point moved past another takes its row and its focus with it
	var station := editor.station_field(2)
	station.text = "1210"
	station.text_changed.emit("1210")
	station.text_submitted.emit("1210")
	await _drawn()
	assert_object(editor.station_field(1)).is_same(station)
	assert_bool(editor.value_field(1).has_focus()).is_true()
	assert_array(editor.points().map(func(point: Dictionary) -> float: return point["station"])).is_equal([1200.0, 1210.0, 1230.0])


## A station typed to the decimetre is stored as typed, though the field shows whole metres.
func test_a_station_between_two_metres_is_kept() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"]])}})
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	var field := panel.parameters_node(0).editor("ballast_crown").station_field(0)
	field.text = "1200.4"
	field.text_changed.emit("1200.4")
	field.text_submitted.emit("1200.4")
	assert_float(float(_last_region()["parameter_profiles"]["ballast_crown"][0]["station"])).is_equal(1200.4)


## A wrong text in a table's field stays there, marked, with the reason, and is sent again only when it is changed.
func test_a_wrong_text_in_the_table_stays_marked() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}})
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	_replies["section.assign"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "not a length"})
	var editor := panel.parameters_node(0).editor("ballast_crown")
	editor.value_field(1).text = "5 %"
	editor.value_field(1).text_submitted.emit("5 %")
	await _drawn()
	assert_str(editor.value_field(1).text).is_equal("5 %")
	assert_str(editor.error_text(1)).is_equal("not a length")
	editor.flush()
	assert_int(_sent().size()).append_failure_message("the same text is not sent twice").is_equal(1)
	_replies.clear()
	editor.value_field(1).text = "1.9 m"
	editor.value_field(1).text_submitted.emit("1.9 m")
	await _drawn()
	assert_str(editor.error_text(1)).is_empty()
	assert_str(String(_last_region()["parameter_profiles"]["ballast_crown"][1]["value"])).is_equal("1.9 m")
	editor.station_field(0).text = "nowhere"
	editor.station_field(0).text_changed.emit("nowhere")
	editor.station_field(0).text_submitted.emit("nowhere")
	assert_str(editor.error_text(0)).contains("no station")
	assert_str(editor.station_field(0).text).is_equal("nowhere")


## *Add a point* never leaves the region: behind the last point while there is room, else in the longest gap.
func test_a_point_is_added_inside_the_region() -> void:
	var one := SectionValues.with_one_more(table([[1000.0, "1 m"], [1990.0, "2 m"]]), START, END, "1 m", "m")
	assert_float(float(one[-1]["station"])).is_equal(1995.0)
	var full := SectionValues.with_one_more(table([[1100.0, "1 m"], [2000.0, "2 m"]]), START, END, "1 m", "m")
	assert_array(full).is_equal(table([[1100.0, "1 m"], [1550.0, "1.5 m"], [2000.0, "2 m"]]))
	# after a split the table goes past the region: the point is placed among those inside it, with the value the whole table has there
	var past := table([[5000.0, "0 m"], [5290.0, "2.9 m"]])
	assert_dict(SectionValues.with_one_more(past, 4900.0, 5100.0, "1 m", "m")[1]).is_equal({"station": 5020.0, "value": "0.2 m"})
	assert_dict(SectionValues.with_one_more(past, 5100.0, 5200.0, "1 m", "m")[1]).is_equal({"station": 5120.0, "value": "1.2 m"})
	assert_float(float(SectionValues.with_one_more(past, 4000.0, 4010.0, "1 m", "m")[0]["station"])).is_equal(4005.0)


## The grey value of a row, a table's first value and *Same along the region* are what the backend works out at the cursor, not the file's.
func test_the_values_are_those_of_the_station() -> void:
	_replies["corridor.section"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"parameters": {"track_spacing": 4.75 if float(params["station"]) > 1100.0 else 4.0, "ballast_crown": 1.75,
			"bed_split": 0.0, "welded_rail": 1.0}, "curve_radius_m": 300.0})
	var panel := _panel()
	await _drawn()
	var rows := panel.parameters_node(0)
	var grey := func(parameter: String) -> String: return (rows.row(parameter).get_node("Row/Expression") as LineEdit).placeholder_text
	assert_str(grey.call("track_spacing")).is_equal("4.75 m")
	assert_str(grey.call("ballast_crown")).is_equal("1.75 m")
	panel.set_cursor(1050.0)
	assert_str(grey.call("track_spacing")).is_equal("4 m")
	panel.set_cursor(NAN)
	assert_str(grey.call("track_spacing")).append_failure_message("at the region's start without a cursor in it").is_equal("4 m")
	panel.set_cursor(1200.0)
	rows.choose("track_spacing", RegionParameters.Mode.SAME)
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"track_spacing": "4.75 m"})
	await _drawn()
	rows.choose("ballast_crown", RegionParameters.Mode.ALONG)
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(table([[1200.0, "1.75 m"]]))
	# a value that cannot be read is said, and nothing is written from the file
	_replies["corridor.section"] = func(_params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("err", {}, {"message": "no"})
	panel._forget_stations()
	var sent := _sent().size()
	rows.choose("bed_split", RegionParameters.Mode.SAME)
	assert_int(_sent().size()).is_equal(sent)
	assert_str(panel.error_text()).contains("could not be read")


## A refusal stands under the parameter's own row, and the row shows again what the region holds.
func test_a_refused_value_is_said_under_its_row() -> void:
	var panel := _panel()
	_replies["section.assign"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "'ballast_crown' must be a length"})
	await panel.set_override(0, "ballast_crown", "5 %")
	await _drawn()
	var row := panel.parameters_node(0).row("ballast_crown")
	assert_str((row.get_node("Error") as Label).text).is_equal("'ballast_crown' must be a length")
	assert_str((row.get_node("Row/Expression") as LineEdit).text).is_empty()
	assert_object(panel.parameters_node(0).row("cut_slope").get_node_or_null("Error")).is_null()


const SMALL := "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


## A second section, which has fewer parameters.
func _with_a_smaller_section(panel: SectionRegionsPanel) -> void:
	panel._sections.append({"name": "single", "source": "project", "section_ref": SMALL, "title": "Single", "mode": "heavy_rail", "roles": [],
		"parameters": ["cut_slope"], "sources": {}})
	panel._draw_rows()


## A section the backend refuses for the region leaves the picker on the one the region has, with the reason under the list.
func test_a_refused_section_does_not_stay_in_the_picker() -> void:
	var panel := _panel({"parameter_profiles": {"bed_split": table([[1200.0, "0"], [1240.0, "1"]])}})
	_with_a_smaller_section(panel)
	await _drawn()
	_replies["section.assign"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "'single' has no parameter 'bed_split'"})
	var picker := func() -> OptionButton: return panel._list.get_node("Region0/Section") as OptionButton
	picker.call().select(1)
	picker.call().item_selected.emit(1)
	assert_str(_last_region()["section_ref"]).is_equal(SMALL)
	await _drawn()
	assert_str(picker.call().text).is_equal("Double")
	assert_str(panel.error_text()).contains("has no parameter")


## Another connection cuts the region while a value is half typed: nothing is stored, and the text, the focus and the caret stay. The same
## for a point of a table and for the transition's length.
func test_a_redraw_stores_nothing_half_typed() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}})
	(panel._state["open"] as Dictionary)["ballast_crown"] = true
	(panel._state["groups"] as Dictionary)[SectionParameterGroups.SLOPES] = true
	panel._draw_rows()
	await _drawn()
	var length := panel._list.get_node("Region0/Transition/Length") as NumberField
	length.text = "1"
	length.text_changed.emit("1")
	panel.parameters_node(0).editor("ballast_crown").value_field(1).text = "1.8"
	var typed := panel.override_field(0, "cut_slope")
	typed.grab_focus()
	assert_bool(typed.has_focus()).is_true()
	typed.text = "1:1"
	typed.caret_column = 2
	panel.mark_stale()
	panel.refresh({"revision": 7, "section_regions": SectionRegionsPanel.split(panel.regions(), 0, 1500.0)})
	await _drawn()
	assert_array(_sent()).is_empty()
	var again := panel.override_field(0, "cut_slope")
	assert_object(again).is_not_same(typed)
	assert_str(again.text).is_equal("1:1")
	assert_int(again.caret_column).is_equal(2)
	assert_bool(again.has_focus()).is_true()
	assert_str(panel.parameters_node(0).editor("ballast_crown").value_field(1).text).is_equal("1.8")
	assert_str((panel._list.get_node("Region0/Transition/Length") as NumberField).text).is_equal("1")
	assert_str((panel._list.get_node("Region1/Transition/Length") as NumberField).text).is_equal("0")
	again.text = "1:1.25"
	again.release_focus()
	await _drawn()
	assert_int(_sent().size()).is_equal(1)
	assert_str((_sent()[0][1]["regions"][0]["parameter_overrides"] as Dictionary)["cut_slope"]).is_equal("1:1.25")


## A refusal stands and its field has the focus when another connection gives the region a section without that parameter: the row, the
## refusal and the text go, and nothing is stored.
func test_a_refusal_goes_with_its_parameter() -> void:
	var panel := _panel()
	_with_a_smaller_section(panel)
	(panel._state["groups"] as Dictionary)[SectionParameterGroups.BALLAST] = true
	await _drawn()
	_replies["section.assign"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no"})
	panel.set_override(0, "ballast_crown", "5 %")
	var other: Dictionary = panel.regions()[0].duplicate(true)
	other["section_ref"] = SMALL
	panel.mark_stale()
	panel.refresh({"revision": 7, "section_regions": [other]})
	await _drawn()
	assert_object(panel.parameters_node(0).row("ballast_crown")).is_null()
	assert_str(panel.error_text()).is_empty()
	panel.parameters_node(0).replace_row("ballast_crown")
	assert_int(_sent().size()).is_equal(1)


## The undo was sent and its event is not here yet: the edit is still made on what the document holds.
func test_an_edit_is_made_on_the_documents_present_regions() -> void:
	var panel := _panel({"parameter_overrides": {"ballast_crown": "1.8 m"}})
	await _drawn()
	var undone: Dictionary = panel.regions()[0].duplicate(true)
	undone["parameter_overrides"] = {}
	_replies["design.get"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"revision": 7, "section_regions": [undone]})
	await panel.set_override(0, "cut_slope", "1:2")
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"cut_slope": "1:2"})


## The tables go with the regions through a split, a merge and a change of the section.
func test_tables_go_with_a_split_region() -> void:
	var tables := {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}
	var panel := _panel({"parameter_profiles": tables}, 1500.0)
	await panel.split_at_cursor(0)
	var regions: Array = _sent()[-1][1]["regions"]
	assert_dict(regions[0]["parameter_profiles"]).is_equal(tables)
	assert_dict(regions[1]["parameter_profiles"]).is_equal(tables)


# --- contract 2: seen while edited --------------------------------------------------------------------------------

func _graph_of(panel: SectionRegionsPanel) -> ProfileGraph:
	panel._state["open"]["ballast_crown"] = true
	panel._draw_rows()
	var graph := panel.parameters_node(0).editor("ballast_crown").graph()
	graph.size = Vector2(280.0, ProfileGraph.HEIGHT_PX)
	return graph


## The graph shows the stretch round the points, the curves of the design as shaded ranges, and the value at the cursor.
func test_the_graph_shows_the_points_the_curves_and_the_value_at_the_cursor() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1280.0, "1.7 m"], [1320.0, "1.75 m"]])}}, 1290.0)
	var graph := _graph_of(panel)
	graph.fit()
	assert_float(graph.view_range()[0]).is_between(START, 1279.0)
	assert_float(graph.view_range()[1]).is_between(1321.0, 1400.0)
	await _drawn()
	graph.queue_redraw()
	await _drawn()
	var editor := panel.parameters_node(0).editor("ballast_crown")
	assert_str(editor.now_text()).contains("1.7125 m")
	graph.show_all(true)
	assert_array(graph.view_range()).is_equal([START, END])
	# from 1300 to 1500 the curve, with both its transitions
	graph.queue_redraw()
	await _drawn()
	assert_int(graph.drawn_curves().size()).is_equal(3)
	assert_float(graph.drawn_curves()[0].position.x).is_equal_approx(graph.to_pixel(1300.0, 1.7).x, 0.5)
	assert_float(graph.drawn_curves()[0].end.x).is_equal_approx(graph.to_pixel(1350.0, 1.7).x, 0.5)
	assert_float(graph.drawn_curves()[1].end.x).is_equal_approx(graph.to_pixel(1450.0, 1.7).x, 0.5)
	assert_float(graph.drawn_curves()[2].end.x).is_equal_approx(graph.to_pixel(1500.0, 1.7).x, 0.5)
	panel.set_cursor(900.0)
	assert_str(editor.now_text()).contains("outside")


## Ctrl+wheel zooms at the pointer, the plain wheel scrolls the panel; the zoom and *Whole region* stay over an edit and a redraw.
func test_the_wheel_zooms_and_the_view_survives_an_edit() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1280.0, "1.7 m"], [1480.0, "1.75 m"]])}}, 1290.0)
	var graph := _graph_of(panel)
	graph.fit()
	var before := graph.view_range().duplicate()
	var under := graph.station_at(100.0)
	var wheel := InputEventMouseButton.new()
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	wheel.position = Vector2(100.0, 50.0)
	graph._gui_input(wheel)
	assert_array(graph.view_range()).append_failure_message("without Ctrl the panel scrolls").is_equal(before)
	wheel.ctrl_pressed = true
	graph._gui_input(wheel)
	assert_float(graph.view_range()[1] - graph.view_range()[0]).is_equal_approx((before[1] - before[0]) / ProfileGraph.ZOOM, 1e-6)
	assert_float(graph.station_at(100.0)).is_equal_approx(under, 1e-6)
	var zoomed := graph.view_range().duplicate()
	await panel.parameters_node(0).editor("ballast_crown").set_point(1, 1480.0, "1.9 m")
	await _drawn()
	graph = panel.parameters_node(0).editor("ballast_crown").graph()
	assert_array(graph.view_range()).is_equal(zoomed)
	panel._draw_rows()
	assert_array(panel.parameters_node(0).editor("ballast_crown").graph().view_range()).is_equal(zoomed)
	panel.parameters_node(0).editor("ballast_crown").whole_button().button_pressed = true
	panel._draw_rows()
	var editor := panel.parameters_node(0).editor("ballast_crown")
	assert_array(editor.graph().view_range()).is_equal([START, END])
	assert_bool(editor.whole_button().button_pressed).is_true()


## A point dragged along the track keeps its value to the last digit; the numbers follow while it moves, and its drop is one change.
func test_a_point_dragged_along_the_track_moves_only_its_station() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.7331 m"], [1300.0, "1.8 m"]])}})
	var graph := _graph_of(panel)
	graph.fit()
	var editor := panel.parameters_node(0).editor("ballast_crown")
	var from := graph.to_pixel(1230.0, 1.7331)
	var target := graph.to_pixel(1260.0, 1.7331)
	_click(graph, from, true)
	_move(graph, target)
	assert_array(_sent()).append_failure_message("a drag sends nothing before its drop").is_empty()
	assert_float(editor.station_field(1).value()).is_equal_approx(1260.0, 1.0)
	assert_str(editor.value_field(1).text).is_equal("1.7331 m")
	_click(graph, target, false)
	assert_int(_sent().size()).is_equal(1)
	var moved: Dictionary = _last_region()["parameter_profiles"]["ballast_crown"][1]
	assert_float(float(moved["station"])).is_equal_approx(1260.0, 1.0)
	assert_str(String(moved["value"])).is_equal("1.7331 m")


## Dragged up and past its neighbour, a point stops before it, and its value is a round one with its unit.
func test_an_undo_ends_the_drag_of_a_point() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.75 m"]])}})
	panel.set_curves([])
	var graph := _graph_of(panel)
	await _drawn()
	var at := graph.to_pixel(1230.0, 1.75)
	_click(graph, at, true)
	_move(graph, at + Vector2(0.0, -20.0))
	assert_dict(panel.parameters_node(0).drafts()).append_failure_message("a drag is not typing").is_empty()
	assert_int(graph.dragged_point()).is_equal(1)
	var undone: Dictionary = panel.regions()[0].duplicate(true)
	undone["parameter_profiles"] = {"ballast_crown": table([[1200.0, "1.7 m"]])}
	panel.mark_stale()
	panel.refresh({"revision": 7, "section_regions": [undone]})
	_move(graph, at + Vector2(0.0, -30.0))
	_click(graph, at + Vector2(0.0, -30.0), false)
	panel.parameters_node(0).flush()
	await _drawn()
	assert_int(graph.dragged_point()).is_equal(-1)
	assert_array(_sent()).is_empty()
	assert_array(panel.parameters_node(0).editor("ballast_crown").points()).is_equal(table([[1200.0, "1.7 m"]]))


func test_a_point_dragged_in_value_takes_a_round_value_and_never_passes_its_neighbour() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1230.0, "1.7331 m"], [1300.0, "1.8 m"]])}})
	var graph := _graph_of(panel)
	graph.fit()
	_click(graph, graph.to_pixel(1230.0, 1.7331), true)
	var target := graph.to_pixel(1500.0, 1.76)
	_move(graph, target)
	_click(graph, target, false)
	var points: Array = _last_region()["parameter_profiles"]["ballast_crown"]
	assert_float(float(points[1]["station"])).is_less(1300.0)
	assert_float(float(points[1]["station"])).is_greater(1290.0)
	var text := String(points[1]["value"])
	assert_float(SectionValues.number_of(text)).is_equal_approx(1.76, 0.003)
	assert_int(text.length()).append_failure_message("not a round value: %s" % text).is_less_equal(7)


# --- contract 3: change it from here to there ---------------------------------------------------------------------

## The dialog starts at the cursor, with the value there; its fields write the four points of a widening that comes and goes.
func test_change_from_here_to_there_writes_the_points_of_a_widening() -> void:
	var panel := _panel()
	panel.open_change("ballast_crown", 0)
	var dialog := panel.change_dialog()
	assert_float((dialog.field("Start") as StationField).value()).is_equal(1200.0)
	assert_str((dialog.field("From") as LineEdit).text).is_equal("1.7 m")
	assert_bool(dialog.get_ok_button().disabled).append_failure_message("nothing to change yet").is_true()
	_type(dialog, "To", "+5 cm")
	_type(dialog, "Over", "5")
	_type(dialog, "Stay", "30")
	assert_str(dialog.sentence_text()).contains("km 1.205")
	assert_str(dialog.sentence_text()).contains("km 1.240")
	await dialog.accept()
	assert_int(_sent().size()).is_equal(1)
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(
		table([[1200.0, "1.7 m"], [1205.0, "1.75 m"], [1235.0, "1.75 m"], [1240.0, "1.7 m"]]))
	assert_bool(dialog.visible).is_false()


func _type(dialog: ChangeAlongDialog, field: String, text: String) -> void:
	var edit := dialog.field(field) as LineEdit
	edit.text = text
	edit.text_changed.emit(text)


## The station where it changes back may be typed instead of the length, and a change that stays has two points.
func test_the_way_back_may_be_a_station_or_left_out() -> void:
	var panel := _panel()
	panel.open_change("cut_slope", 0)
	var dialog := panel.change_dialog()
	_type(dialog, "To", "1:2")
	(dialog.field("Until") as StationField).grab_focus()
	_type(dialog, "Until", "km 1.300")
	assert_float((dialog.field("Stay") as NumberField).value()).is_equal_approx(90.0, 1e-9)
	assert_float(float(dialog.table()[2]["station"])).is_equal_approx(1300.0, 1e-9)
	(dialog.field("Back") as CheckBox).button_pressed = false
	assert_array(dialog.table()).is_equal(table([[1200.0, "1:1.5"], [1210.0, "1:2"]]))
	dialog.hide()


## What a table says at `station`.
static func _said(points: Array, station: float) -> float:
	return SectionValues.value_at(SectionValues.numbers(points), station)


static func _change(start: float, to: String, over: float, stay: float = NAN) -> Dictionary:
	return {"start": start, "from": "1.7 m", "auto": true, "to": to, "over": over, "stay": stay, "end": END, "unit": "m"}


## The true curve of a change in a table, metre by metre: outside it the table's own values stay. With the way back it ends in the table's
## value there; without it the new value holds until one length before the next point, then goes to that point's value.
func test_a_change_keeps_the_points_outside_it() -> void:
	var held := table([[1100.0, "1.6 m"], [1210.0, "1.9 m"], [1400.0, "1.7 m"], [1800.0, "1.6 m"]])
	var back: Dictionary = _change(1190.0, "2.1 m", 10.0, 30.0)
	var made: Array = ChangeAlong.built(held, back)["points"]
	for station in range(1000, 2001):
		if station <= 1190 or station >= 1240:
			assert_float(_said(made, station)).append_failure_message("at %d" % station).is_equal_approx(_said(held, station), 1e-6)
		elif station >= 1200 and station <= 1230:
			assert_float(_said(made, station)).is_equal(2.1)
	var stays := _change(1200.0, "1.8 m", 10.0)
	made = ChangeAlong.built(held, stays)["points"]
	for station in range(1000, 2001):
		if station <= 1200 or station >= 1400:
			assert_float(_said(made, station)).append_failure_message("at %d" % station).is_equal_approx(_said(held, station), 1e-6)
		elif station >= 1210 and station <= 1390:
			assert_float(_said(made, station)).append_failure_message("the new value holds at %d" % station).is_equal(1.8)
	assert_float(_said(made, 1395.0)).is_equal_approx(1.75, 1e-9)
	assert_str(ChangeAlong.sentence(held, stays, ChangeAlong.built(held, stays))).contains("1.8 m from km 1.210 to km 1.390, then 1.7 m from km 1.400 on, as the table says")
	# without room for the length before the next point: straight to it
	var tight := _change(1385.0, "1.8 m", 10.0)
	made = ChangeAlong.built(held, tight)["points"]
	assert_float(_said(made, 1395.0)).is_equal(1.8)
	assert_float(_said(made, 1397.5)).is_equal_approx(1.75, 1e-9)
	assert_float(_said(made, 1400.0)).is_equal(1.7)
	assert_str(ChangeAlong.sentence(held, tight, ChangeAlong.built(held, tight))).contains("straight to 1.7 m")


## What lies past the region's end is said, with the value there; a start at the end is none.
func test_a_change_past_the_regions_end_is_said() -> void:
	var change := _change(1980.0, "1.9 m", 40.0)
	var made := ChangeAlong.built([], change)
	assert_array(made["points"]).is_equal(table([[1980.0, "1.7 m"], [2000.0, "1.8 m"]]))
	assert_str(ChangeAlong.sentence([], change, made)).contains("The region ends at km 2.000: the value there is 1.8 m.")
	assert_str(String(ChangeAlong.built([], _change(2000.0, "1.9 m", 10.0))["error"])).is_not_empty()


## A sign makes a difference, an equals sign the value itself; what could mean two things is refused with a sentence.
func test_the_new_value_is_a_value_or_a_difference() -> void:
	var good := [["+5 cm", "1.7 m", "m", 1.75], ["-5 cm", "1.7 m", "m", 1.65], ["1.8 m", "1.7 m", "m", 1.8], ["= -5 cm", "1.7 m", "m", -0.05],
		["+0.05", "1.7 m", "m", 1.75], ["+20", "50 mm", "m", 0.07], ["+5 %", "1.7 m", "m", 1.785], ["-10 %", "2 m", "m", 1.8], ["+1 %", "5 %", "", 0.06],
		["+0.5", "0", "", 0.5], ["+5 cm", "1,7 m", "m", 1.75]]
	for case: Array in good:
		var made := ChangeAlong.typed_value(String(case[0]), String(case[1]), String(case[2]))
		assert_str(String(made["error"])).append_failure_message(str(case)).is_empty()
		assert_float(SectionValues.number_of(String(made["text"]))).append_failure_message(str(case)).is_equal_approx(float(case[3]), 1e-9)
	for case: Array in [["+1", "5 %", ""], ["+0.5", "1:1.5", ""], ["+5 %", "0.4", ""], ["+5 kg", "1.7 m", "m"], ["+5 cm", "ballast_crown", "m"], ["+x", "1.7 m", "m"],
			["=", "1.7 m", "m"]]:
		var made := ChangeAlong.typed_value(String(case[0]), String(case[1]), String(case[2]))
		assert_str(String(made["error"])).append_failure_message(str(case)).is_not_empty()
		assert_str(String(made["text"])).is_empty()


## OK builds on the table the region has then: a point another connection made stays; a refusal, and a region that is gone, stay in the
## dialog; an impossible station of the way back takes OK away.
func test_the_dialog_writes_on_the_present_table() -> void:
	var panel := _panel()
	panel.open_change("ballast_crown", 0)
	var dialog := panel.change_dialog()
	_type(dialog, "To", "1.8 m")
	(dialog.field("Until") as StationField).grab_focus()
	_type(dialog, "Until", "km 1.100")
	assert_bool(dialog.get_ok_button().disabled).is_true()
	_type(dialog, "Stay", "30")
	assert_bool(dialog.get_ok_button().disabled).append_failure_message("the length typed last holds").is_false()
	(dialog.field("Back") as CheckBox).button_pressed = false
	var other: Dictionary = panel.regions()[0].duplicate(true)
	other["parameter_profiles"] = {"ballast_crown": table([[1100.0, "1.6 m"], [1700.0, "1.6 m"]])}
	panel.mark_stale()
	panel.refresh({"revision": 7, "section_regions": [other]})
	assert_str((dialog.field("From") as LineEdit).text).append_failure_message("the value before is the present one").is_equal("1.6 m")
	await dialog.accept()
	assert_array(_last_region()["parameter_profiles"]["ballast_crown"]).is_equal(
		table([[1100.0, "1.6 m"], [1200.0, "1.6 m"], [1210.0, "1.8 m"], [1690.0, "1.8 m"], [1700.0, "1.6 m"]]))
	await _drawn()
	panel.open_change("ballast_crown", 0)
	_type(dialog, "To", "5 %")
	_replies["section.assign"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "not a length"})
	await dialog.accept()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_text()).is_equal("not a length")
	var sent := _sent().size()
	panel.mark_stale()
	panel.refresh({"revision": 8, "section_regions": SectionRegionsPanel.split(panel.regions(), 0, 1500.0)})
	await dialog.accept()
	assert_int(_sent().size()).is_equal(sent)
	assert_str(dialog.error_text()).contains("nothing was changed")
	dialog.hide()


## *Value before* follows the start until the user types another.
func test_a_refusal_in_the_dialog_goes_with_it() -> void:
	var panel := _panel()
	await panel.open_change("ballast_crown", 0)
	var dialog := panel.change_dialog()
	_replies["section.assign"] = func(_params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "not so"})
	_type(dialog, "To", "+5 cm")
	await dialog.accept()
	assert_str(dialog.error_text()).is_equal("not so")
	assert_str(panel.error_text()).is_empty()
	_type(dialog, "To", "+6 cm")
	assert_str(dialog.error_text()).is_empty()
	_type(dialog, "Until", "2100")
	assert_bool(dialog.get_ok_button().disabled).is_true()
	assert_str(dialog.sentence_text()).contains("The region ends at km 2.000")
	dialog.hide()


func test_the_value_before_follows_the_start() -> void:
	var panel := _panel({"parameter_profiles": {"ballast_crown": table([[1200.0, "1.7 m"], [1300.0, "1.8 m"]])}})
	panel.open_change("ballast_crown", 0)
	var dialog := panel.change_dialog()
	_type(dialog, "Start", "km 1.250")
	assert_str((dialog.field("From") as LineEdit).text).is_equal("1.75 m")
	(dialog.field("Until") as StationField).grab_focus()
	_type(dialog, "Until", "km 1.400")
	_type(dialog, "Over", "20")
	assert_float((dialog.field("Until") as StationField).value()).append_failure_message("a station typed stays").is_equal(1400.0)
	assert_float((dialog.field("Stay") as NumberField).value()).is_equal_approx(130.0, 1e-9)
	_type(dialog, "From", "1.6 m")
	_type(dialog, "Start", "km 1.260")
	assert_str((dialog.field("From") as LineEdit).text).is_equal("1.6 m")
	dialog.hide()


# --- contract 4: named groups -------------------------------------------------------------------------------------

## The groups stand in their order without an empty one; an unknown parameter goes to Other under its own name.
func test_the_parameters_stand_in_named_groups() -> void:
	var grouped := SectionParameterGroups.grouped(names())
	assert_array(grouped.map(func(entry: Array) -> StringName: return entry[0])).is_equal(Array(SectionParameterGroups.ORDER))
	assert_array(grouped[1][1]).append_failure_message("what follows from others last").is_equal(["welded_rail", "ballast_crown", "ballast_toe"])
	assert_array(grouped[5][1]).is_equal(["my_own_value"])
	assert_int(SectionParameterGroups.grouped(["cut_slope"]).size()).is_equal(1)
	var rows := _panel().parameters_node(0)
	assert_bool(rows.is_group_shown(SectionParameterGroups.BALLAST)).is_true()
	assert_bool(rows.is_group_shown(SectionParameterGroups.TRACK)).is_false()
	assert_str((rows.row("ballast_crown").get_node("Row/Caption") as Label).text).is_equal("Crown width from axis")
	assert_str((rows.row("ballast_crown").get_node("State/Name") as Label).text).is_equal("ballast_crown")
	assert_str((rows.row("ballast_crown").get_node("Row/Caption") as Label).tooltip_text).contains("Document 7 (2020) art. 4.2")
	assert_str((rows.row("my_own_value").get_node("Row/Caption") as Label).text).is_equal("my_own_value")


## What the section works out itself stands under *Computed values* of its group; one the region changes is in sight, and the search finds all.
func test_computed_values_stand_apart_until_changed_or_searched() -> void:
	var panel := _panel()
	var rows := panel.parameters_node(0)
	assert_bool(rows.row("ballast_crown").is_visible_in_tree()).is_true()
	assert_bool(rows.row("ballast_toe").is_visible_in_tree()).is_false()
	rows.set_computed_open(SectionParameterGroups.BALLAST, true)
	assert_bool(rows.row("ballast_toe").is_visible_in_tree()).is_true()
	rows.set_computed_open(SectionParameterGroups.BALLAST, false)
	rows.search_field().text = "foot"
	rows.search_field().text_changed.emit("foot")
	assert_bool(rows.row("ballast_toe").is_visible_in_tree()).is_true()
	rows.search_field().text = ""
	rows.search_field().text_changed.emit("")
	await panel.set_override(0, "ballast_toe", "3.5 m")
	await _drawn()
	assert_bool(panel.parameters_node(0).row("ballast_toe").is_visible_in_tree()).is_true()


## The search finds a parameter by its title, its name in the file and its group, in a closed group too; what is open stays over an edit.
func test_the_search_finds_by_title_and_by_name() -> void:
	var panel := _panel()
	var rows := panel.parameters_node(0)
	rows.search_field().text = "Slope CUT"
	rows.search_field().text_changed.emit("Slope CUT")
	assert_bool(rows.row("cut_slope").is_visible_in_tree()).is_true()
	assert_bool(rows.row("ballast_crown").is_visible_in_tree()).is_false()
	rows.search_field().text = "cut_sl"
	rows.search_field().text_changed.emit("cut_sl")
	await panel.set_override(0, "cut_slope", "1:2")
	await _drawn()
	rows = panel.parameters_node(0)
	assert_str(rows.search_field().text).append_failure_message("the search stays over an edit").is_equal("cut_sl")
	rows.search_field().text = "nothing like it"
	rows.search_field().text_changed.emit("nothing like it")
	assert_bool((rows.get_node("NoMatch") as Label).visible).is_true()
	rows.search_field().text = ""
	rows.search_field().text_changed.emit("")
	assert_bool(rows.is_group_shown(SectionParameterGroups.SLOPES)).append_failure_message("the search opened no group for good").is_false()


## The section's own form stands in the same groups with the same search; a formula has its value beside it, a plain value none.
func test_the_sections_own_values_stand_in_the_same_groups() -> void:
	var form := SectionParameterForm.new()
	add_child(form)
	auto_free(form)
	form.set_request(_request)
	await form.show_section(REF, DESIGN)
	assert_bool(form.groups().is_group_shown(SectionParameterGroups.BALLAST)).is_true()
	assert_bool(form.groups().is_group_shown(SectionParameterGroups.TRACK)).is_false()
	assert_str(form.caption("ballast_crown").text).is_equal("Crown width from axis")
	assert_bool((form.groups().row("ballast_crown").get_node("Under/Value") as Label).visible).is_false()
	var formula := form.groups().row("ballast_toe").get_node("Under/Value") as Label
	assert_bool(formula.visible).is_true()
	assert_str(formula.text).is_equal("= 3.400 m")
	form.groups().search_field().text_changed.emit("cut_slope")
	form.groups().search_field().text = "cut_slope"
	form.groups()._filter()
	assert_bool(form.field("cut_slope").is_visible_in_tree()).is_true()


## Every parameter of every shipped section is in the table, so no form shows a bare name of the file.
func test_every_shipped_parameter_has_a_plain_name() -> void:
	var root := ProjectSettings.globalize_path("res://").path_join("../backend/packages/design/src/coypu_design").simplify_path()
	var missing := {}
	var seen := 0
	for folder: String in ["sections/catalogue", "packs/cz_rail/sections"]:
		for file in DirAccess.get_files_at(root.path_join(folder)):
			var inside := false
			for line in FileAccess.get_file_as_string(root.path_join(folder).path_join(file)).split("\n"):
				if not line.begins_with(" ") and not line.is_empty():
					inside = line.begins_with("parameters:")
				elif inside and line.begins_with("  ") and line[2] not in [" ", "#"]:
					var parameter := line.strip_edges().get_slice(":", 0)
					seen += 1
					if not SectionParameterGroups.is_known(parameter):
						missing[parameter] = file
	assert_int(seen).is_greater(300)
	assert_dict(missing).is_empty()


# --- contract 5: the ballast bed at a glance ----------------------------------------------------------------------

## One bed, two beds, or the section's own rule, over the whole region.
func test_one_bed_two_beds_or_by_the_spacing() -> void:
	var panel := _panel()
	var glance := panel.parameters_node(0).glance(SectionParameterGroups.TWO_TRACKS)
	assert_bool(glance.choice("Spacing").button_pressed).is_true()
	glance.choice("Two").pressed.emit()
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"bed_split": "1"})
	await _drawn()
	glance = panel.parameters_node(0).glance(SectionParameterGroups.TWO_TRACKS)
	assert_bool(glance.choice("Two").button_pressed).is_true()
	assert_str(glance.line_text()).contains("two beds")
	assert_bool(glance.choice("Along").button_pressed).is_false()
	glance.choice("Spacing").pressed.emit()
	assert_dict(_last_region()["parameter_overrides"]).is_empty()


## The beds split from the cursor on over the length typed, and join again further on. The points that follow go up to the first that has the
## new state already, so a later way back stays.
func test_the_beds_split_from_the_cursor_and_join_again() -> void:
	var panel := _panel()
	await _drawn()
	var glance := panel.parameters_node(0).glance(SectionParameterGroups.TWO_TRACKS)
	glance.over_field().set_value(40.0)
	glance.part_button().pressed.emit()
	assert_array(_last_region()["parameter_profiles"]["bed_split"]).is_equal(table([[1200.0, "0"], [1240.0, "1"]]))
	await _drawn()
	assert_bool(glance.choice("Along").button_pressed).is_true()
	panel.set_cursor(1500.0)
	assert_str(glance.part_button().text).contains("Join")
	glance.part_button().pressed.emit()
	assert_array(_last_region()["parameter_profiles"]["bed_split"]).is_equal(table([[1200.0, "0"], [1240.0, "1"], [1500.0, "1"], [1540.0, "0"]]))
	var held := table([[1400.0, "0"], [1450.0, "1"]])
	assert_array(ChangeAlong.turned(held, 1100.0, "0", "1", 50.0, END)).is_equal(table([[1100.0, "0"], [1150.0, "1"], [1450.0, "1"]]))
	held.append_array(table([[1700.0, "1"], [1750.0, "0"]]))
	assert_array(ChangeAlong.turned(held, 1100.0, "0", "1", 50.0, END)).is_equal(
		table([[1100.0, "0"], [1150.0, "1"], [1450.0, "1"], [1700.0, "1"], [1750.0, "0"]]))
	assert_array(ChangeAlong.turned(table([[1100.0, "0"], [1150.0, "1"]]), 1300.0, "1", "0", 50.0, END)).is_equal(
		table([[1100.0, "0"], [1150.0, "1"], [1300.0, "1"], [1350.0, "0"]]))


## By the spacing the beds may be apart at the region's start and together at the cursor: a table of two points would change what lies before
## the cursor, so nothing is written, and the sentence offers the other ways.
func test_splitting_keeps_what_the_spacing_gives_before_the_cursor() -> void:
	_replies["corridor.section"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"parameters": {"bed_split": 1.0 if float(params["station"]) < 1100.0 else 0.0}, "curve_radius_m": 0.0})
	var panel := _panel()
	await _drawn()
	panel.parameters_node(0).glance(SectionParameterGroups.TWO_TRACKS).part_button().pressed.emit()
	await _drawn()
	assert_array(_sent()).is_empty()
	assert_str(panel.error_text()).contains("100 % apart at km 1.000")
	assert_str((panel.parameters_node(0).row("bed_split").get_node("Error") as Label).text).is_equal(panel.error_text())


## The spacing is looked at along the whole way from the region's start: a wider place set for a part of the second track, too short for the
## even steps, is found, and one after the cursor does not matter.
func test_splitting_looks_at_the_spacing_all_along() -> void:
	var wide := [1101.0, 1103.0]
	_replies["corridor.section"] = func(params: Dictionary) -> IpcEnvelope:
		var station := float(params["station"])
		return ChecksFakes.envelope("res", {"parameters": {"bed_split": 1.0 if station >= wide[0] and station <= wide[1] else 0.0}, "curve_radius_m": 0.0})
	_replies["design.get"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"derived": {"rule": {"d": 4.0, "overrides": [{"station_from": wide[0], "station_to": wide[1], "d": 6.0}]}}} \
			if params["design_id"] == "second" else {})
	var panel := _panel({"bindings": {"other_track": "second"}})
	await _drawn()
	panel.turn_beds(0, 50.0)
	await _drawn()
	assert_array(_sent()).is_empty()
	assert_str(panel.error_text()).contains("100 % apart at km 1.101")
	wide[0] = 1301.0
	wide[1] = 1303.0
	panel._forget_stations()
	panel.turn_beds(0, 50.0)
	await _drawn()
	assert_array(_last_region()["parameter_profiles"]["bed_split"]).is_equal(table([[1200.0, "0"], [1250.0, "1"]]))


## Welded rail is a switch in its own row, once: an override only where it differs from the section, a table by its menu.
func test_welded_rail_yes_or_no() -> void:
	var panel := _panel()
	var rows := panel.parameters_node(0)
	assert_object(rows.row("welded_rail").get_node_or_null("Row/Expression")).is_null()
	assert_bool(rows.switch_button("welded_rail", "Yes").button_pressed).is_true()
	rows.switch_button("welded_rail", "No").pressed.emit()
	assert_dict(_last_region()["parameter_overrides"]).is_equal({"welded_rail": "0"})
	await _drawn()
	assert_bool(rows.switch_button("welded_rail", "No").button_pressed).is_true()
	assert_int(rows.mode_of("welded_rail")).is_equal(RegionParameters.Mode.SAME)
	rows.switch_button("welded_rail", "Yes").pressed.emit()
	assert_dict(_last_region()["parameter_overrides"]).is_empty()
	await _drawn()
	rows.choose("welded_rail", RegionParameters.Mode.ALONG)
	assert_array(_last_region()["parameter_profiles"]["welded_rail"]).is_equal(table([[1200.0, "1"]]))


static func station_values(radius: float, welded := 1.0) -> Dictionary:
	return {"curve_radius": radius, "welded_rail": welded, "bed_widening": 0.05, "bed_heaping": 0.1, "radius_basic": 480.0, "radius_widened": 430.0,
		"radius_heaped": 290.0, "radius_anchor_3": 240.0, "radius_anchor_2": 220.0, "radius_anchor_1": 190.0}


## The line says the shape and why, by the radii the backend gives for the station.
func test_the_shape_at_the_cursor_is_said_with_its_reason() -> void:
	var cases := [[0.0, 1.0, "straight", 0], [480.0, 1.0, "basic bed", 0], [350.0, 0.0, "jointed", 0], [450.0, 1.0, "widened bed", 0],
		[350.0, 1.0, "widened and raised", 0], [250.0, 1.0, "every third", 3], [230.0, 1.0, "every second", 2], [200.0, 1.0, "every sleeper", 1],
		[150.0, 1.0, "Too tight", -1]]
	for case: Array in cases:
		var at := station_values(float(case[0]), float(case[1]))
		assert_str(BedGlance.shape_text(at)).contains(String(case[2]))
		assert_int(BedGlance.anchors_of(at)).is_equal(int(case[3]))
	assert_str(BedGlance.shape_text(station_values(350.0))).contains("350 m, below 430 m")
	assert_str(BedGlance.shape_text(station_values(450.0))).contains("450 m, below 480 m")
	# a section that works its shape out is believed: the values are the backend's, eased over the run-out
	var worked := station_values(350.0)
	worked.merge({"changes": 1.0, "widened": 0.05, "raised": 0.1, "wider_l": 0.0, "wider_r": 0.05, "higher_l": 0.0, "higher_r": 0.1})
	assert_str(BedGlance.shape_text(worked)).contains("widened and raised bed, since the curve's radius is 350 m")
	worked.merge({"wider_r": 0.048, "higher_r": 0.0, "raised": 0.0}, true)
	assert_str(BedGlance.shape_text(worked)).contains("on the way to the widened bed, 4.8 of 5 cm wider")
	worked.merge({"wider_r": 0.05, "higher_r": 0.02}, true)
	assert_str(BedGlance.shape_text(worked)).contains("on the way to the widened and raised bed, 2 of 10 cm higher")
	# a sleeper that takes no widening keeps the basic bed, and the curve is no less tight for it
	worked.merge({"changes": 0.0, "widened": 0.0, "wider_r": 0.0, "higher_r": 0.0, "curve_radius": 150.0}, true)
	assert_str(BedGlance.shape_text(worked)).contains("these sleepers take no wider one")
	assert_str(BedGlance.shape_text(worked)).contains("Too tight for welded rail")


## The line says the bed at the cursor, that it is being read, that it could not be, or that the cursor is elsewhere.
func test_the_line_tells_busy_from_outside() -> void:
	var panel := _panel()
	await _drawn()
	var line := func() -> BedGlance: return panel.parameters_node(0).glance(SectionParameterGroups.BALLAST)
	assert_str(line.call().line_text()).contains("straight")
	_gate_open = false
	panel.set_cursor(1300.0)
	assert_bool(line.call().is_busy()).append_failure_message("the line before is pale until the new one is read").is_true()
	panel.set_cursor(900.0)
	assert_bool(line.call().is_busy()).is_false()
	assert_str(line.call().line_text()).contains("Put the cursor in this region")
	panel.set_cursor(1300.0)
	assert_str(line.call().line_text()).contains("reading")
	_replies["corridor.section"] = func(_params: Dictionary) -> IpcEnvelope: return ChecksFakes.envelope("err", {}, {"message": "no"})
	_gate_open = true
	for i in 10:
		await get_tree().process_frame
	assert_str(line.call().line_text()).contains("could not be read")


## The values are read once per station, and only while a region's parameters are open.
func test_a_station_is_read_once() -> void:
	var panel := _panel()
	await _drawn()
	var read := func() -> int: return _calls.filter(func(call: Array) -> bool: return call[0] == "corridor.section").size()
	assert_int(read.call()).is_equal(1)
	panel.set_cursor(1201.0)
	await _drawn()
	panel.set_cursor(1200.0)
	await _drawn()
	assert_int(read.call()).is_equal(2)
	# the regions shown again, as after an edit of the section itself: the station is read again
	panel.show_regions(DESIGN, panel.regions(), panel._sections, [], Vector2(START, END), 1201.0)
	await _drawn()
	assert_int(read.call()).is_equal(3)
	panel.set_overrides_open(0, false)
	panel.set_cursor(1202.0)
	await _drawn()
	assert_int(read.call()).is_equal(3)


# --- values --------------------------------------------------------------------------------------------------------

func test_values_are_read_and_written_as_the_file_writes_them() -> void:
	var cases := {"1.7 m": 1.7, "50mm": 0.05, "5 %": 0.05, "1:1.5": 1.0 / 1.5, "0.5": 0.5, "1,7 m": 1.7, "1.7 m + 0.05 m": 1.75, "-2 %": -0.02}
	for text: String in cases:
		assert_float(SectionValues.number_of(text)).append_failure_message(text).is_equal_approx(float(cases[text]), 1e-12)
	for text: String in ["ballast_crown", "max(1 m, 2 m)", "1:0", "", "1.7 m 2", "1 m + 5 %"]:
		assert_bool(is_nan(SectionValues.number_of(text))).append_failure_message(text).is_true()
	assert_str(SectionValues.text_like(0.055, "50 mm", "m")).is_equal("55 mm")
	assert_str(SectionValues.text_like(0.5, "1:1.5", "")).is_equal("1:2")
	assert_str(SectionValues.text_like(1.75, "crown + 1", "m")).is_equal("1.75 m")
	# a mass per metre has no unit in the file's language: it is written as the file writes it, and shown as people do
	assert_float(SectionValues.number_of("60.03 kg / 1 m")).is_equal(60.03)
	assert_str(SectionValues.text_like(60.03, "60.03 kg / 1 m", "m^-1 kg")).is_equal("60.03 kg / 1 m")
	assert_str(SectionValues.text_like(60.03, "mass / spacing", "m^-1 kg")).is_equal("60.03 kg / 1 m")
	assert_str(SectionValues.shown("60.03 kg / 1 m")).is_equal("60.03 kg/m")
	assert_str(SectionValues.stored("54 kg/m")).is_equal("54 kg / 1 m")
	assert_str(SectionValues.text_like(2.5, "a * b", "m^2 kg")).is_equal("2.5 * (1 m)^2 * 1 kg")
	Fmt.set_decimal_separator(",")
	assert_str(SectionValues.shown("1.7 m")).is_equal("1,7 m")
	assert_str(SectionValues.shown("max(1.7 m, 2 m)")).is_equal("max(1.7 m, 2 m)")
	Fmt.set_decimal_separator("")


func test_a_table_runs_straight_between_its_points_and_stays_beyond_them() -> void:
	var pairs := SectionValues.numbers(table([[1200.0, "1.7 m"], [1230.0, "1.76 m"]]))
	assert_float(SectionValues.value_at(pairs, 1100.0)).is_equal(1.7)
	assert_float(SectionValues.value_at(pairs, 1210.0)).is_equal_approx(1.72, 1e-12)
	assert_float(SectionValues.value_at(pairs, 1300.0)).is_equal(1.76)
	assert_bool(SectionValues.is_changing(pairs, 1210.0)).is_true()
	assert_bool(SectionValues.is_changing(pairs, 1230.0)).is_false()


## One edit in a table of 200 points, in a section of 74 parameters: from the command to the frame that shows it.
func test_one_edit_of_a_long_table_is_drawn_at_once() -> void:
	_more = 74 - values().size()
	var points := table(range(200).map(func(index: int) -> Array: return [START + 5.0 * index, "1.7 m" if index % 2 == 0 else "1.75 m"]))
	var panel := _panel({"parameter_profiles": {"ballast_crown": points}})
	(panel._state["open"] as Dictionary)["ballast_crown"] = true
	panel._draw_rows()
	await _drawn()
	var editor := panel.parameters_node(0).editor("ballast_crown")
	assert_int(editor.points().size()).is_equal(200)
	var samples := []
	for sample in 11:
		points = points.duplicate(true)
		points[100]["value"] = "%.2f m" % (1.8 + 0.01 * sample)
		var began := Time.get_ticks_usec()
		await panel.set_points(0, "ballast_crown", points)
		await _drawn()
		samples.append((Time.get_ticks_usec() - began) / 1000.0)
		assert_str(editor.value_field(100).text).is_equal(SectionValues.shown(points[100]["value"]))
	print("T-321 one edit of a 200-point table, ms: median %.1f, all %s" % [TimingBudget.median(samples), samples])
	TimingBudget.assert_within_budget(self, samples, 100.0, "one edit of a table drawn")

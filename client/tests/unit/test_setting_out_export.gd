extends GdUnitTestSuite
## The setting-out table's dialog, the project's map scale and height system in the Inspector, and the ground length beside a measured
## one (T-309), against a stubbed backend.

const _PATH := "/projects/table.xlsx"

var _sent: Array[Dictionary] = []
var _replies := {}  # method -> IpcEnvelope


func before_test() -> void:
	_sent.clear()
	_replies = {
		"design.export_setting_out": _envelope("res", {"path": _PATH, "rows": 34, "warning_refs": []}),
		"project.map_scale": _envelope("res", {"projection_mm_per_km": -89.81, "height_mm_per_km": -28.21, "combined_mm_per_km": -118.01,
			"height_system": "Bpv", "height_system_set": false}),
		"project.set_setting": _envelope("res", {}),
	}


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	return _replies.get(method)


func _dialog() -> SettingOutExportDialog:
	var dialog := SettingOutExportDialog.new()
	dialog.requester = _stub
	dialog.job_ids = func() -> String: return "job-1"
	add_child(dialog)
	auto_free(dialog)
	var alignments: Array[Dictionary] = [{"alignment_id": "d-1", "name": "Main line"}, {"alignment_id": "d-2", "name": "Siding"}]
	dialog.prepare(alignments, "d-2", "EPSG:5514")
	dialog.path_field().text = _PATH
	return dialog


func _choose(choice: OptionButton, index: int) -> void:
	choice.select(index)
	choice.item_selected.emit(index)


func test_the_offsets_are_numbers_between_semicolons() -> void:
	assert_array(SettingOutExportDialog.parse_offsets("-2,5; 3 ;")).is_equal([-2.5, 3.0])
	assert_array(SettingOutExportDialog.parse_offsets("")).is_empty()
	assert_object(SettingOutExportDialog.parse_offsets("2.5 m")).is_null()


func test_the_form_is_sent_as_the_widgets_hold_it() -> void:
	var dialog := _dialog()
	dialog.line_check("left_rail").button_pressed = true
	dialog.offsets_field().text = "-3"
	dialog.interval_field().set_value(12.5)
	_choose(dialog.order_choice(), 1)
	_choose(dialog.format_choice(), 2)
	assert_str(dialog.path_field().text).is_equal("/projects/table.pdf")
	var outcome := await dialog.run_export()
	assert_bool(outcome["ok"]).is_true()
	assert_int(_sent.size()).is_equal(1)
	assert_dict(_sent[0]["params"]).is_equal({"design_id": "d-2", "points": "both", "interval_m": 12.5, "lines": ["axis", "left_rail"],
		"offsets": [-3.0], "order": "YX", "decimals": 3, "format": "pdf", "language": "en", "path": "/projects/table.pdf",
		"overwrite": false, "job_id": "job-1"})
	assert_str(dialog.summary_text()).is_equal("Setting-out table written: table.xlsx, 34 points")


func test_y_and_x_are_offered_for_the_krovak_grid_alone() -> void:
	var dialog := _dialog()
	assert_int(dialog.order_choice().item_count).is_equal(2)
	_choose(dialog.order_choice(), 1)
	var none: Array[Dictionary] = []
	dialog.prepare(none, "", "EPSG:5514")
	assert_str(dialog.collect_form()["order"]).is_equal("YX")
	dialog.prepare(none, "", "EPSG:32633")
	assert_int(dialog.order_choice().item_count).is_equal(1)
	assert_str(dialog.collect_form()["order"]).is_equal("EN")
	assert_array(SettingOutExportDialog.orders_of("EPSG:8353")).is_equal(["EN", "YX"])
	assert_array(SettingOutExportDialog.orders_of("")).is_equal(["EN"])


func test_the_main_points_need_no_interval() -> void:
	var dialog := _dialog()
	dialog.interval_field().text = "x"
	dialog.interval_field().text_changed.emit("x")
	await dialog.run_export()
	assert_str(dialog.error_text()).contains("interval must be from 0.1 to")
	_choose(dialog.points_choice(), 1)
	assert_bool(dialog.interval_field().editable).is_false()
	await dialog.run_export()
	assert_bool((_sent[0]["params"] as Dictionary).has("interval_m")).is_false()


func test_a_form_that_cannot_be_written_sends_nothing() -> void:
	var dialog := _dialog()
	dialog.line_check("axis").button_pressed = false
	await dialog.run_export()
	assert_str(dialog.error_text()).is_equal("Tick the axis or a rail, or type an offset.")
	dialog.offsets_field().text = "two"
	await dialog.run_export()
	assert_str(dialog.error_text()).contains("such as -2.5; 3")
	assert_array(_sent).is_empty()


func test_a_refusal_stays_in_the_dialog() -> void:
	_replies["design.export_setting_out"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "a file is there"})
	var dialog := _dialog()
	var outcome := await dialog.run_export()
	assert_bool(outcome["ok"]).is_false()
	assert_str(dialog.error_text()).is_equal("a file is there")
	assert_bool(dialog.is_busy()).is_false()


func test_the_inspector_says_the_map_scale_and_the_height_system() -> void:
	var section: AccuracySection = auto_free(AccuracySection.new())
	section.requester = _stub
	add_child(section)
	await section.refresh()
	assert_bool(section.visible).is_true()
	assert_str(section.scale_label().text).is_equal("−118.0 mm/km\nprojection −89.8, height −28.2")
	assert_str(section.heights_field().text).is_empty()
	assert_str(section.heights_field().placeholder_text).is_equal("Bpv")
	section.heights_field().text = " EVRF2007 "
	_replies["project.map_scale"].result.merge({"height_system": "EVRF2007", "height_system_set": true}, true)
	await section.commit()
	assert_dict(_sent[1]["params"]).is_equal({"key": "heights.system", "value": "EVRF2007"})
	assert_str(section.heights_field().text).is_equal("EVRF2007")
	section.heights_field().text = ""
	_replies["project.set_setting"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no"})
	await section.commit()
	assert_that((_sent[3]["params"] as Dictionary)["value"]).is_null()
	assert_str(section.heights_field().text).is_equal("EVRF2007")
	assert_str(section.error_label().text).is_equal("no")


func test_a_source_says_its_height_system_and_when_it_is_not_the_projects() -> void:
	assert_str(InspectorPanel._height_text({"height_system": "Bpv", "height_warning": null})).is_equal("Bpv")
	assert_str(InspectorPanel._height_text({"height_system": null, "height_warning": {"key": "t309.none", "message": "ask who made it"}})) \
		.is_equal("Not named\nask who made it")


func test_a_project_off_a_map_projection_says_so() -> void:
	_replies["project.map_scale"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "key": "map_scale.no_projection", "message": "no map"})
	var section: AccuracySection = auto_free(AccuracySection.new())
	section.requester = _stub
	add_child(section)
	await section.refresh()
	assert_bool(section.visible).is_true()
	assert_str(section.scale_label().text).is_equal("no map")


func test_the_ground_length_is_shown_when_it_differs_by_more_than_a_millimetre() -> void:
	var far := {"horizontal_length": 1000.0, "ground_length": 1000.118014, "length": 1000.0, "points": [], "segments": []}
	assert_str(GroundLength.line(far)).is_equal("On the ground 1000.118 m, 118 mm longer than on the map")
	assert_array(MeasureText.result_lines(MeasureText.PATH, far)).contains([GroundLength.line(far)])
	assert_str(GroundLength.line({"horizontal_length": 100.0, "ground_length": 99.9976})).contains("2.4 mm shorter")
	assert_str(GroundLength.line({"horizontal_length": 8.0, "ground_length": 8.000944})).is_empty()
	assert_str(GroundLength.line({"horizontal_length": 8.0, "ground_length": null})).is_empty()

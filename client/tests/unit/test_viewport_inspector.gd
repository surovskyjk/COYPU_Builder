extends GdUnitTestSuite
## The viewport inspector, the Viewport options… dialog extended (T-221 B, contract 9 and the revised Part B, point 1), against the
## stub backend of [SheetEditingFixture]. It edits the kind of a viewport without model content, the target and its range as Generate
## set enters them, the orientation, the scale with its presets, a profile's vertical scale, the layer, status and stage filters, and
## the hidden labels. Each Apply sends one partial `viewport.set` holding what changed. Fit range takes `fits_to` from the viewport's
## overflow issue and is offered only while the composition lists one.

var _fixture: SheetEditingFixture


func before_test() -> void:
	_fixture = SheetEditingFixture.new(get_tree())


func _options(viewport_id: String) -> ViewportOptionsDialog:
	var page := await _fixture.page(self)
	await page.open_viewport_options(viewport_id)
	return page.options_dialog()


func _set_params(index := 0) -> Dictionary:
	return _fixture.of("viewport.set")[index]["params"]


func _select(choice: OptionButton, metadata: Variant) -> void:
	for index in choice.item_count:
		if choice.get_item_metadata(index) == metadata:
			choice.select(index)
			choice.item_selected.emit(index)
			return
	assert_bool(false).append_failure_message("no item %s" % str(metadata)).is_true()


func test_an_unchanged_dialog_sends_nothing_and_the_plan_shows_its_fields() -> void:
	var dialog := await _options("v1")
	assert_bool(dialog.kind_choice().is_visible_in_tree()).is_false()
	assert_bool(dialog.alignment_choice().is_visible_in_tree()).is_true()
	assert_str(dialog.alignment_choice().get_item_text(dialog.alignment_choice().selected)).contains("Main line")
	assert_float(dialog.from_field().value()).is_equal(1200.0)
	assert_float(dialog.to_field().value()).is_equal(1800.0)
	assert_bool(dialog.orientation_choice().is_visible_in_tree()).is_true()
	assert_bool(dialog.vertical_choice().is_visible_in_tree()).is_false()
	assert_bool(dialog.fit_button().is_visible_in_tree()).is_false()
	assert_object(dialog.layer_check("track")).is_not_null()
	assert_bool(dialog.layer_check("track").button_pressed).is_true()
	# The two columns keep the dialog short enough for its buttons at 1280 × 800.
	assert_float(dialog.get_contents_minimum_size().y).is_less(600.0)
	assert_object(await dialog.apply()).is_null()
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	assert_bool(dialog.visible).is_false()


func test_the_target_range_is_entered_in_metres_and_sent_alone() -> void:
	var dialog := await _options("v1")
	dialog.to_field().set_value(2100.0)
	dialog.to_field().value_edited.emit(2100.0)
	await dialog.apply()
	assert_dict(_set_params()).is_equal({"sheet_id": "s-1", "viewport_id": "v1", "target": {
		"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1200.0, "s_to": 2100.0}})
	# Outside the alignment, or reversed, it is refused with a sentence and nothing is sent.
	await (dialog.get_parent() as SheetsPage).open_viewport_options("v1")
	assert_float(dialog.to_field().value()).is_equal(2100.0)
	dialog.to_field().set_value(9000.0)
	dialog.to_field().value_edited.emit(9000.0)
	assert_object(await dialog.apply()).is_null()
	assert_str(dialog.error_label().text).contains("within the alignment")
	dialog.from_field().set_value(1700.0)
	dialog.to_field().set_value(1600.0)
	dialog.to_field().value_edited.emit(1600.0)
	assert_object(await dialog.apply()).is_null()
	assert_int(_fixture.of("viewport.set").size()).is_equal(1)
	dialog.hide()


func test_fit_range_is_offered_only_with_the_overflow_issue_and_takes_its_fits_to() -> void:
	_fixture.composition = SheetEditingFixture.compose_result([
		{"key": ViewportOptionsDialog.OVERFLOW_KEY, "message": "", "args": {"fits_to": 1712.375}, "viewport_id": "v1"}])
	var dialog := await _options("v1")
	assert_bool(dialog.fit_button().is_visible_in_tree()).is_true()
	dialog.fit_button().pressed.emit()
	assert_float(dialog.to_field().value()).is_equal(1712.375)
	await dialog.apply()
	assert_dict(_set_params()["target"]).is_equal({"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1200.0, "s_to": 1712.375})
	# The issue names v1 only: v2 offers no Fit range.
	await (dialog.get_parent() as SheetsPage).open_viewport_options("v2")
	assert_bool(dialog.fit_button().is_visible_in_tree()).is_false()
	assert_bool(is_nan(ViewportOptionsDialog.fits_to([], "v1"))).is_true()
	dialog.hide()


func test_orientation_scale_presets_and_filters_are_sent_as_they_change() -> void:
	var dialog := await _options("v1")
	_select(dialog.orientation_choice(), "angle")
	assert_bool(dialog.angle_box().is_visible_in_tree()).is_true()
	dialog.angle_box().value = 30.5
	_select(dialog.scale_preset_choice(), 2000)
	assert_float(dialog.scale_box().value).is_equal(2000.0)
	dialog.layer_check("structure").button_pressed = false
	dialog.status_check("existing").button_pressed = false
	_select(dialog.stage_choice(), "st-2")
	_select(dialog.stage_mode_choice(), "up_to")
	await dialog.apply()
	assert_dict(_set_params()).is_equal({"sheet_id": "s-1", "viewport_id": "v1", "orientation": 30.5, "scale_n": 2000,
		"layers": ["frame", "track"], "statuses": ["new", "modified", "to_be_removed"], "stage": {"stage_id": "st-2", "mode": "up_to"}})
	# Read back, and cleared: north up, every layer and status, every stage.
	var page := dialog.get_parent() as SheetsPage
	await page.open_viewport_options("v1")
	assert_float(dialog.angle_box().value).is_equal(30.5)
	assert_bool(dialog.layer_check("structure").button_pressed).is_false()
	assert_bool(dialog.status_check("existing").button_pressed).is_false()
	_select(dialog.orientation_choice(), "north_up")
	dialog.layer_check("structure").button_pressed = true
	dialog.status_check("existing").button_pressed = true
	_select(dialog.stage_choice(), "")
	await dialog.apply()
	assert_dict(_set_params(1)).is_equal({"sheet_id": "s-1", "viewport_id": "v1", "orientation": "north_up", "layers": [], "statuses": [],
		"clear_stage": true})


func test_a_layer_filter_of_globs_ticks_the_layers_it_passes() -> void:
	assert_bool(ViewportOptionsDialog.layer_selected("track", [])).is_true()
	assert_bool(ViewportOptionsDialog.layer_selected("track_axis", ["track*"])).is_true()
	assert_bool(ViewportOptionsDialog.layer_selected("structure", ["track*", "frame"])).is_false()


func test_a_profile_has_a_vertical_scale_and_a_legend_may_become_notes() -> void:
	_fixture.viewport("v2")["kind"] = "profile"
	_fixture.viewport("v2")["vertical_n"] = 100
	var dialog := await _options("v2")
	assert_bool(dialog.vertical_choice().is_visible_in_tree()).is_true()
	assert_bool(dialog.orientation_choice().is_visible_in_tree()).is_false()
	assert_int(dialog.vertical_choice().item_count).is_equal(ViewportOptionsDialog.VERTICAL_PRESETS.size())
	_select(dialog.vertical_choice(), 200)
	await dialog.apply()
	assert_dict(_set_params()).is_equal({"sheet_id": "s-1", "viewport_id": "v2", "vertical_n": 200})
	var page := dialog.get_parent() as SheetsPage
	await page.open_viewport_options("v3")
	assert_bool(dialog.kind_choice().is_visible_in_tree()).is_true()
	assert_bool(dialog.alignment_choice().is_visible_in_tree()).is_false()
	_select(dialog.kind_choice(), "notes")
	await dialog.apply()
	assert_dict(_set_params(1)).is_equal({"sheet_id": "s-1", "viewport_id": "v3", "kind": "notes"})
	# A kind with model content is not offered; build_params ignores one asked for.
	var built := ViewportOptionsDialog.build_params("s-1", _fixture.viewport("v1"), {"kind": "legend"})
	assert_dict(built["params"]).is_equal({"sheet_id": "s-1", "viewport_id": "v1"})


## A table's options (T-284): its columns in the chosen order, its heading, and the range only for what lies on a track.
func test_a_table_chooses_its_source_its_columns_and_their_order() -> void:
	(_fixture.sheet["viewports"] as Array).append({"id": "v5", "kind": "table", "rect": [250.0, 100.0, 200.0, 80.0], "scale_n": 1,
		"target": {"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1200.0, "s_to": 1800.0},
		"options": {"source": "alignment_elements"}, "dimensions": [], "label_overrides": {}})
	var dialog := await _options("v5")
	var panel := dialog.table_options()
	assert_bool(panel.is_visible_in_tree()).is_true()
	assert_bool(dialog.from_field().is_visible_in_tree()).is_true()
	assert_bool(dialog.legend_box().is_visible_in_tree()).is_false()
	assert_float(dialog.get_contents_minimum_size().y).is_less(600.0)
	assert_object(await dialog.apply()).is_null()
	assert_int(_fixture.of("viewport.set").size()).is_equal(0)
	var page := dialog.get_parent() as SheetsPage
	await page.open_viewport_options("v5")
	# The radius goes first and the hand is left out.
	var root := panel.column_list().get_root()
	root.get_child(5).select(0)
	for step in 5:
		panel.move_column(-1)
	root.get_child(6).set_checked(0, false)
	await dialog.apply()
	assert_dict(_set_params()).is_equal({"sheet_id": "s-1", "viewport_id": "v5", "options": {"source": "alignment_elements",
		"columns": "radius,number,element,station_from,station_to,length,cant,parameter,easting,northing"}})
	# Read back in that order, the column left out after the others.
	await page.open_viewport_options("v5")
	assert_str(String(panel.entries()[0]["name"])).is_equal("radius")
	assert_dict(panel.entries()[10]).is_equal({"name": "hand", "shown": false})
	# The project data has no track: the range goes, and the target with it.
	panel.choose_source("project_data")
	assert_bool(dialog.from_field().is_visible_in_tree()).is_false()
	await dialog.apply()
	assert_dict(_set_params(1)).is_equal({"sheet_id": "s-1", "viewport_id": "v5", "target": {"kind": "none"}, "options": {"source": "project_data"}})
	# Structures list the variant's until kept to a range, which starts as the whole design.
	await page.open_viewport_options("v5")
	panel.choose_source("structures")
	assert_bool(dialog.from_field().is_visible_in_tree()).is_false()
	panel.ranged_box().button_pressed = true
	assert_bool(dialog.from_field().is_visible_in_tree()).is_true()
	await dialog.apply()
	assert_dict(_set_params(2)["target"]).is_equal({"kind": "alignment_range", "alignment_id": "a-1", "s_from": 1000.0, "s_to": 3500.0})


func test_every_source_and_column_of_a_table_has_a_name() -> void:
	for source: String in TableOptionsPanel.COLUMNS:
		assert_str(TableOptionsPanel.source_name(source)).is_not_equal(source)
		for column: String in TableOptionsPanel.COLUMNS[source]:
			assert_str(TableOptionsPanel.column_name(column)).is_not_equal(column)
	assert_str(TableOptionsPanel.option_of("quantities", TableOptionsPanel.listed("quantities", ""))).is_empty()
	assert_str(TableOptionsPanel.option_of("quantities", TableOptionsPanel.listed("quantities", "unit, nothing, wbs"))).is_equal("unit,wbs")


func test_a_hidden_label_is_listed_and_shown_again_at_once() -> void:
	_fixture.viewport("v1")["label_overrides"] = {
		"station:v1:km1": {"offset_mm": null, "rotation_rad": null, "hidden": true},
		"station:v1:km2": {"offset_mm": [2.0, 1.0], "rotation_rad": null, "hidden": true},
	}
	var dialog := await _options("v1")
	var rows := dialog.hidden_rows()
	assert_int(rows.size()).is_equal(2)
	assert_str(String(rows[0]["key"])).is_equal("station:v1:km1")
	(rows[1]["button"] as Button).pressed.emit()
	assert_bool(await _fixture.wait(func() -> bool: return _fixture.of("viewport.set").size() == 1)).is_true()
	assert_dict(_set_params()["label_overrides"]).is_equal({
		"station:v1:km1": {"offset_mm": null, "rotation_rad": null, "hidden": true},
		"station:v1:km2": {"offset_mm": [2.0, 1.0], "rotation_rad": null, "hidden": false},
	})
	assert_bool(await _fixture.wait(func() -> bool: return dialog.hidden_rows().size() == 1)).is_true()
	dialog.hide()


func test_the_scale_and_the_angle_are_refused_out_of_range() -> void:
	var viewport := _fixture.viewport("v1")
	var built := ViewportOptionsDialog.build_params("s-1", viewport, {"scale_n": 0})
	assert_bool(bool(built["ok"])).is_false()
	built = ViewportOptionsDialog.build_params("s-1", viewport, {"orientation": 400.0})
	assert_bool(bool(built["ok"])).is_false()
	built = ViewportOptionsDialog.build_params("s-1", viewport, {"orientation": "along_alignment", "scale_n": 1000})
	assert_dict(built["params"]).is_equal({"sheet_id": "s-1", "viewport_id": "v1"})

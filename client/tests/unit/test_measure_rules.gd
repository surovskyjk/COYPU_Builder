extends GdUnitTestSuite
## The measuring rules in the app (T-322): the dialog's two questions with both volumes, what Apply stores, the rules' line and the other
## value's tooltip in the Quantities panel, and the Inspector's Volumes: its range, its rows and its table. The replies are a fake's.

const DESIGN := "1a2b3c4d-0000-4000-8000-00000000000a"
## The Inspector's quiet moment, and a frame or two.
const QUIET_MS := 420
const VARIANT := "0b1c2d3e-0000-4000-8000-000000000001"

var _sent: Array[Dictionary] = []
var _project := {"fill_from": "original_ground", "ballast_sleepers": "included"}
var _refuse := ""
var _reason := ""
var _junction_beds := 0.0
var _sleepers: Array = ["mass"]


func before_test() -> void:
	_sent.clear()
	_project = {"fill_from": "original_ground", "ballast_sleepers": "included"}
	_refuse = ""
	_reason = ""
	_junction_beds = 0.0
	_sleepers = ["mass"]


func after_test() -> void:
	Session.selection().clear()


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params})
	await get_tree().process_frame
	match method:
		"quantities.get":
			return ChecksFakes.envelope("res", _quantities(params))
		"project.set_setting":
			if String(params["key"]) == _refuse:
				return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "not now"})
			var all: Dictionary = {params["key"]: params["value"]}.merged(params.get("also", {}))
			for key: String in all:
				var rule := key.trim_prefix("measure.")
				_project[rule] = all[key] if all[key] != null else MeasureRules.VALUES[rule][0]
			return ChecksFakes.envelope("res", {"key": params["key"], "value": params["value"]})
		"corridor.solids":
			if float(params.get("station_from", 0.0)) >= float(params.get("station_to", 900.0)):
				return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no such range"})
			return ChecksFakes.envelope("res", _solids(params))
		"design.get":
			return ChecksFakes.envelope("res", {"section_regions": [{"station_from": 0.0, "station_to": 400.0},
				{"station_from": 400.0, "station_to": 900.0}]})
	return ChecksFakes.envelope("res", {})


func _quantities(_params: Dictionary) -> Dictionary:
	var fill := {"code": "earthworks.fill", "dimension": "volume", "value": 1000.25, "count": 1, "basis": "original_ground",
		"other": [{"basis": "stripped_ground", "value": 1200.75}]}
	var bed := {"code": "layer.ballast.volume", "dimension": "volume", "value": 500.0, "count": 1, "basis": "included",
		"other": [{"basis": "deducted", "value": 430.5}]}
	var cut := {"code": "earthworks.cut", "dimension": "volume", "value": 10.0, "count": 1, "basis": "", "other": []}
	return {"variant_id": VARIANT, "history_position": 3, "stale": false, "keys": [], "count": 3, "total": [cut, fill, bed],
		"groups": [{"labels": [], "count": 3, "sums": [cut, fill, bed]}], "not_measured": [],
		"rules": _project.duplicate(), "project_rules": _project, "junction_beds": _junction_beds, "sleepers": _sleepers,
		"rule_totals": [{"basis": "original_ground", "value": 1000.25}, {"basis": "stripped_ground", "value": 1200.75},
			{"basis": "included", "value": 500.0}, {"basis": "deducted", "value": 430.5}]}


func _solids(params: Dictionary) -> Dictionary:
	var from := float(params.get("station_from", 0.0))
	var to := float(params.get("station_to", 900.0))
	var here: Variant = 12.5 if params.has("station") else null
	var none := {"design_id": DESIGN, "station_from": from, "station_to": to, "rules": _project, "reason": _reason, "solids": []}
	if not _reason.is_empty():
		return none
	none["solids"] = [
		{"kind": "layer", "code": "layer.ballast.volume", "name": "ballast", "title": "Ballast bed", "material": "crushed rock", "sleepers": "drawn",
			"measure": {"basis": "included", "volume_m3": to - from, "area_m2": here},
			"other": [{"basis": "deducted", "volume_m3": 0.5 * (to - from), "area_m2": here}]},
		{"kind": "fill", "code": "earthworks.fill", "name": "fill", "title": "", "material": "", "sleepers": "",
			"measure": {"basis": "original_ground", "volume_m3": 20.0, "area_m2": here},
			"other": [{"basis": "stripped_ground", "volume_m3": 25.0, "area_m2": here}]},
		{"kind": "fill_zone", "code": "earthworks.fill.core", "name": "core", "title": "Core", "material": "gravel", "sleepers": "",
			"measure": {"basis": "original_ground", "volume_m3": 20.0, "area_m2": here}, "other": []},
		{"kind": "cut", "code": "earthworks.cut", "name": "cut", "title": "", "material": "", "sleepers": "",
			"measure": {"basis": "", "volume_m3": 3.0, "area_m2": here}, "other": []},
	]
	return none


func _session() -> QuantitiesSession:
	var session := QuantitiesSession.new()
	session.set_request_override(_fake)
	add_child(session)
	auto_free(session)
	return session


func _dialog() -> MeasureRulesDialog:
	var dialog := MeasureRulesDialog.new()
	dialog.setup(_session())
	add_child(dialog)
	auto_free(dialog)
	return dialog


func _section() -> SolidsInspectorSection:
	var section := SolidsInspectorSection.new()
	section.set_request(_fake)
	add_child(section)
	auto_free(section)
	return section


func _sent_of(method: String) -> Array:
	return _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == method).map(func(entry: Dictionary) -> Dictionary: return entry["params"])


# --- the dialog -----------------------------------------------------------------------------------------------------

func test_the_dialog_shows_the_project_s_rules_and_both_volumes() -> void:
	_project = {"fill_from": "stripped_ground", "ballast_sleepers": "included"}
	var dialog := _dialog()
	await dialog.refresh()
	assert_str(dialog.chosen(MeasureRules.FILL_FROM)).is_equal("stripped_ground")
	assert_str(dialog.chosen(MeasureRules.BALLAST)).is_equal("included")
	assert_str(dialog.drawing(MeasureRules.FILL_FROM).value()).is_equal("stripped_ground")
	for pair: Array in [["original_ground", 1000.25], ["stripped_ground", 1200.75], ["included", 500.0], ["deducted", 430.5]]:
		assert_str(dialog.amount_label(pair[0]).text).is_equal("%s m³" % Fmt.number(pair[1], 2))


func test_an_answer_changes_the_drawing_and_apply_stores_only_what_changed() -> void:
	var dialog := _dialog()
	await dialog.refresh()
	var stored := [0]
	dialog.stored.connect(func() -> void: stored[0] += 1)
	dialog.box("deducted").button_pressed = true
	assert_bool(dialog.box("included").button_pressed).is_false()
	assert_str(dialog.drawing(MeasureRules.BALLAST).value()).is_equal("deducted")
	assert_bool(await dialog.apply()).is_true()
	assert_array(_sent_of("project.set_setting")).is_equal([{"key": "measure.ballast_sleepers", "value": "deducted"}])
	assert_int(stored[0]).is_equal(1)
	# Back to the default: the setting is removed, so a new project and this one say the same.
	await dialog.refresh()
	dialog.box("included").button_pressed = true
	await dialog.apply()
	assert_object(_sent_of("project.set_setting")[-1]["value"]).is_null()
	await dialog.refresh()
	assert_bool(await dialog.apply()).is_true()
	assert_int(stored[0]).is_equal(2)
	assert_int(_sent_of("project.set_setting").size()).is_equal(2)


func test_both_answers_are_stored_in_one_step_and_told_once() -> void:
	var dialog := _dialog()
	await dialog.refresh()
	var stored := [0]
	dialog.stored.connect(func() -> void: stored[0] += 1)
	dialog.box("stripped_ground").button_pressed = true
	dialog.box("deducted").button_pressed = true
	assert_bool(await dialog.apply()).is_true()
	assert_array(_sent_of("project.set_setting")).is_equal([
		{"key": "measure.fill_from", "value": "stripped_ground", "also": {"measure.ballast_sleepers": "deducted"}}])
	assert_int(stored[0]).is_equal(1)


func test_the_dialog_says_whose_volume_a_sleeper_has_and_what_the_turnouts_beds_hold() -> void:
	var dialog := _dialog()
	await dialog.refresh()
	assert_str(dialog.source_label().text).is_equal("In this project the sleeper's volume is worked out from its mass.")
	assert_bool(dialog.beds_label().visible).is_false()
	_junction_beds = 80.5
	_sleepers = ["drawn", "section"]
	await dialog.refresh()
	assert_bool(dialog.beds_label().visible).is_true()
	assert_str(dialog.beds_label().text).contains("%s\u00a0m³" % Fmt.number(80.5, 2)).contains("bearers")
	assert_str(dialog.source_label().text).contains("drawn body").contains("the section gives")


func test_a_refusal_stays_in_the_dialog() -> void:
	_refuse = "measure.fill_from"
	var dialog := _dialog()
	await dialog.refresh()
	dialog.box("stripped_ground").button_pressed = true
	assert_bool(await dialog.apply()).is_false()
	assert_str(dialog.note_label().text).is_not_empty()
	assert_str(String(dialog.note_label().theme_type_variation)).is_equal("ErrorLabel")


func test_the_group_s_menu_opens_the_rules() -> void:
	var editor := QuantitiesEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, null)
	editor.set_request_override(_fake)
	var popup := editor.group().menu_button().get_popup()
	var index := popup.get_item_index(QuantitiesGroup.MENU_RULES)
	assert_str(popup.get_item_text(index)).is_equal("Measuring rules…")
	popup.id_pressed.emit(QuantitiesGroup.MENU_RULES)
	await await_millis(80)
	assert_bool(editor.rules_dialog().visible).is_true()
	assert_bool(editor.windows().has(editor.rules_dialog())).is_true()
	assert_int(editor.rules_dialog().size.y).append_failure_message("taller than its texts need").is_less(660)
	editor.rules_dialog().hide()


# --- the panel ------------------------------------------------------------------------------------------------------

func test_the_panel_names_the_rules_once_and_a_value_s_tooltip_gives_the_other() -> void:
	var session := _session()
	var panel := QuantitiesPanel.new()
	panel.setup(session)
	add_child(panel)
	auto_free(panel)
	await session.refresh()
	assert_bool(panel.rules_label().visible).is_true()
	assert_str(panel.rules_label().text).is_equal("Fill: original ground · Ballast: with sleepers")
	assert_int(panel.rules_label().get_line_count()).is_equal(1)
	assert_str(panel.rules_label().tooltip_text).contains("Fill: from the original ground.\nBallast bed: with the space of its sleepers.")
	var fill := panel.find_row(PackedStringArray(), "earthworks.fill", true)
	assert_str(fill.get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(Fmt.number(1000.25, 2))
	assert_str(fill.get_tooltip_text(QuantitiesPanel.COL_QUANTITY)).is_equal(
		"%s\u00a0m³ from the original ground\n%s\u00a0m³ from the stripped ground" % [Fmt.number(1000.25, 2), Fmt.number(1200.75, 2)])
	var cut := panel.find_row(PackedStringArray(), "earthworks.cut", true)
	assert_str(cut.get_tooltip_text(QuantitiesPanel.COL_QUANTITY)).is_empty()


func test_no_rule_is_named_where_nothing_depends_on_one() -> void:
	assert_str(MeasureRules.line({"rules": _project, "rule_totals": []})).is_empty()
	assert_str(MeasureRules.line({})).is_empty()
	assert_str(MeasureRules.line({"rules": {"fill_from": "stripped_ground", "ballast_sleepers": "included"},
		"rule_totals": [{"basis": "original_ground", "value": 1.0}, {"basis": "stripped_ground", "value": 2.0}]})).is_equal(
		"Fill: stripped ground")


func test_the_line_says_that_the_turnouts_beds_keep_their_bearers_space() -> void:
	var answer := {"rules": {"fill_from": "original_ground", "ballast_sleepers": "deducted"}, "junction_beds": 80.5,
		"rule_totals": [{"basis": "deducted", "value": 2.0}]}
	assert_str(MeasureRules.line(answer)).is_equal("Ballast: without sleepers (turnouts: with, %s\u00a0m³)" % Fmt.number(80.5, 2))
	assert_str(MeasureRules.sentences(answer)).contains("still hold the space of their bearers")
	answer["rules"]["ballast_sleepers"] = "included"
	answer["rule_totals"] = [{"basis": "included", "value": 2.0}]
	assert_str(MeasureRules.line(answer)).is_equal("Ballast: with sleepers")


func test_the_compare_tab_names_the_rules_of_the_comparison() -> void:
	var session := _session()
	var panel := QuantitiesPanel.new()
	panel.setup(session)
	add_child(panel)
	auto_free(panel)
	await session.refresh()
	session.set("_compare", {"rules": {"fill_from": "stripped_ground", "ballast_sleepers": "included"},
		"total": [{"code": "earthworks.fill.core"}, {"code": "earthworks.cut"}]})
	assert_str(panel.rules_label().text).is_equal("Fill: original ground · Ballast: with sleepers")
	(panel.get_node(^"Tabs") as TabContainer).current_tab = QuantitiesPanel.TAB_COMPARE
	assert_str(panel.rules_label().text).is_equal("Fill: stripped ground")
	(panel.get_node(^"Tabs") as TabContainer).current_tab = QuantitiesPanel.TAB_QUANTITIES
	assert_str(panel.rules_label().text).is_equal("Fill: original ground · Ballast: with sleepers")


func test_a_length_in_a_structure_and_a_zone_priced_as_fill_are_said() -> void:
	var text := QuantitiesPanel.footer_text([{"entity_id": DESIGN, "kind": "corridor", "reason": "structure", "length_m": 31.5}])
	assert_str(text).is_equal("%s: the layers are not measured over %s m in structures." % [DESIGN, Fmt.number(31.5, 1)])
	assert_str(QuantitiesPanel.as_fill_text([])).is_empty()
	assert_str(QuantitiesPanel.as_fill_text(["earthworks.fill.capping", "earthworks.fill.core"])).contains("capping, core")


func test_a_zone_of_the_fill_has_a_title() -> void:
	assert_str(QuantitiesSession.code_title("earthworks.fill.capping")).is_equal("Embankment (fill): capping")
	assert_str(QuantitiesSession.code_scope("earthworks.fill.capping")).is_not_empty()


# --- the Inspector's Volumes ----------------------------------------------------------------------------------------

func test_a_picked_place_shows_its_region_s_solids_with_their_areas() -> void:
	var section := _section()
	await section.show_place({"design_id": DESIGN, "station": 450.0, "region_id": 1})
	assert_dict(_sent_of("corridor.solids")[-1]).is_equal({"design_id": DESIGN, "station_from": 400.0, "station_to": 900.0, "station": 450.0})
	assert_bool(section.visible).is_true()
	assert_float(section.from_field().value()).is_equal(400.0)
	assert_float(section.to_field().value()).is_equal(900.0)
	assert_int(section.rows().get_child_count()).is_equal(4)
	var bed := section.rows().get_node("Solid_layer_ballast_volume/Column")
	assert_str((bed.get_node("Row/Title") as Label).text).is_equal("Ballast bed")
	assert_str((bed.get_node("Row/Volume") as Label).text).is_equal("%s m³" % Fmt.number(500.0, 2))
	assert_str((bed.get_node("Detail") as Label).text).is_equal(
		"crushed rock · %s\u00a0m² at %s · %s\u00a0m³ without the space of the sleepers · the sleeper's volume is that of the drawn body" % [
		Fmt.number(12.5, 2), Fmt.station(450.0), Fmt.number(250.0, 2)])
	assert_str((section.rows().get_node("Solid_earthworks_fill/Column/Row/Title") as Label).text).is_equal("Embankment (fill), all zones")
	assert_int((section.rows().get_node("Solid_earthworks_fill_core") as MarginContainer).get_theme_constant(&"margin_left")).is_greater(0)
	assert_str(section.rule_text()).is_equal("Ballast bed: with the space of its sleepers. Fill: from the original ground.")


func test_an_end_is_typed_or_taken_from_the_cursor_on_the_same_track() -> void:
	var section := _section()
	await section.show_place({"design_id": DESIGN, "station": 450.0, "region_id": 1})
	assert_bool(section.cursor_button("from").disabled).is_true()
	assert_bool(section.take_cursor("from")).is_false()
	EventBus.station_hovered.emit("another", 5.0, &"view")
	assert_bool(section.cursor_button("from").disabled).is_true()
	EventBus.station_hovered.emit(DESIGN, 512.5, &"view")
	EventBus.station_hovered.emit(DESIGN, NAN, &"view")
	assert_bool(section.cursor_button("from").disabled).is_false()
	section.cursor_button("from").pressed.emit()
	await await_millis(QUIET_MS)
	assert_float(float(_sent_of("corridor.solids")[-1]["station_from"])).is_equal(512.5)
	section.to_field().value_edited.emit(600.0)
	await await_millis(QUIET_MS)
	assert_dict(_sent_of("corridor.solids")[-1]).is_equal({"design_id": DESIGN, "station_from": 512.5, "station_to": 600.0, "station": 450.0})
	assert_str((section.rows().get_node("Solid_layer_ballast_volume/Column/Row/Volume") as Label).text).is_equal("%s m³" % Fmt.number(87.5, 2))


func test_a_design_shows_the_whole_corridor_and_a_chosen_region_its_own() -> void:
	var section := _section()
	await section.show_design(DESIGN)
	assert_dict(_sent_of("corridor.solids")[-1]).is_equal({"design_id": DESIGN})
	EventBus.corridor_region_selected.emit("another", 1.0, 2.0)
	EventBus.corridor_region_selected.emit(DESIGN, 0.0, 400.0)
	await await_millis(QUIET_MS)
	assert_dict(_sent_of("corridor.solids")[-1]).is_equal({"design_id": DESIGN, "station_from": 0.0, "station_to": 400.0})
	var before := section.reads()
	EventBus.corridor_built.emit("another")
	EventBus.corridor_built.emit(DESIGN)
	Backend.document_changed.emit({})
	EventBus.corridor_built.emit(DESIGN)
	assert_int(section.reads()).is_equal(before)
	await await_millis(QUIET_MS)
	assert_int(section.reads()).append_failure_message("a burst of changes is read once").is_equal(before + 1)


func test_a_section_out_of_sight_reads_when_it_is_seen_again() -> void:
	var holder := VBoxContainer.new()
	add_child(holder)
	auto_free(holder)
	var section := SolidsInspectorSection.new()
	section.set_request(_fake)
	holder.add_child(section)
	await section.show_design(DESIGN)
	assert_int(section.reads()).is_equal(1)
	holder.visible = false
	Backend.document_changed.emit({})
	await await_millis(QUIET_MS)
	assert_int(section.reads()).is_equal(1)
	holder.visible = true
	await await_millis(QUIET_MS)
	assert_int(section.reads()).is_equal(2)


func test_a_refused_range_says_so_with_no_volumes_of_another_and_can_be_typed_again() -> void:
	var section := _section()
	await section.show_design(DESIGN)
	section.to_field().value_edited.emit(300.0)
	section.from_field().value_edited.emit(500.0)
	await await_millis(QUIET_MS)
	assert_bool(section.visible).is_true()
	assert_str(section.message_text()).is_equal("no such range")
	assert_int(section.rows().get_child_count()).is_equal(0)
	assert_str(section.rule_text()).is_empty()
	assert_bool(section.copy_button().disabled).is_true()
	section.from_field().value_edited.emit(100.0)
	await await_millis(QUIET_MS)
	assert_str(section.message_text()).is_empty()
	assert_int(section.rows().get_child_count()).is_equal(4)


func test_a_corridor_that_is_not_current_says_why_and_a_design_without_one_shows_nothing() -> void:
	_reason = "corridor_not_built"
	var design := _section()
	await design.show_design(DESIGN)
	assert_bool(design.visible).is_false()
	_reason = "corridor_stale"
	await design.show_design(DESIGN)
	assert_bool(design.visible).is_true()
	assert_str(design.message_text()).is_equal("The corridor is out of date: build it again to see its volumes.")
	assert_int(design.rows().get_child_count()).is_equal(0)
	assert_bool(design.copy_button().disabled).is_true()


func test_the_table_pastes_as_rows_and_cells() -> void:
	var section := _section()
	await section.show_place({"design_id": DESIGN, "station": 450.0, "region_id": 1})
	var copied: Array[String] = []
	section.set_copy_seam(func(text: String) -> void: copied.append(text))
	section.copy_button().pressed.emit()
	var lines := copied[0].split("\n")
	assert_int(lines.size()).is_equal(6)
	for line: String in lines.slice(1):
		assert_int(line.split("\t").size()).is_equal(6)
	assert_array(Array(lines[2].split("\t"))).is_equal(["Ballast bed", "crushed rock", Fmt.number(500.0, 2), "with the space of the sleepers",
		Fmt.number(250.0, 2), Fmt.number(12.5, 2)])


func test_the_inspector_gets_the_section_for_a_corridor_and_for_a_design() -> void:
	var host := Control.new()
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var editor := QuantitiesEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_fake)
	shell.inspector_panel().rebuilt.emit(InspectorPanel.SUBJECT_ALIGNMENT, DESIGN)
	var section := editor.solids_section()
	await await_millis(QUIET_MS)
	assert_object(section.get_parent()).is_same(shell.inspector_panel().content())
	assert_bool(section.visible).is_true()
	assert_str(section.design_id()).is_equal(DESIGN)
	# A rebuilt Inspector keeps the range the user chose and the cursor's station; another subject has its own.
	EventBus.station_hovered.emit(DESIGN, 33.0, &"view")
	section.take_cursor("from")
	await await_millis(QUIET_MS)
	shell.inspector_panel().rebuilt.emit(InspectorPanel.SUBJECT_ALIGNMENT, DESIGN)
	assert_object(editor.solids_section()).is_not_same(section)
	assert_bool(editor.solids_section().cursor_button("to").disabled).is_false()
	await await_millis(QUIET_MS)
	assert_dict(_sent_of("corridor.solids")[-1]).is_equal({"design_id": DESIGN, "station_from": 33.0, "station_to": 900.0})
	shell.inspector_panel().rebuilt.emit(InspectorPanel.SUBJECT_ALIGNMENT, "another")
	await await_millis(QUIET_MS)
	assert_dict(_sent_of("corridor.solids")[-1]).is_equal({"design_id": "another"})
	shell.inspector_panel().rebuilt.emit(InspectorPanel.SUBJECT_PROJECT, "")
	assert_object(editor.solids_section()).is_null()

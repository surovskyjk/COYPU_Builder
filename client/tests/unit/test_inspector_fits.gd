extends GdUnitTestSuite
## The Inspector fits its card (T-268, contract 1, F376): at 1280 × 800 and 1600 × 900, in Engineering and in Sandbox, a design's section
## regions and section parameters with a long section name, long parameter names, typical tags and long values ask for no more width
## than the card's body has, so no sideways scroll bar shows and no field's right edge is cut; the long texts end in an ellipsis, and
## their tooltips hold them whole.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const SIZES: Array[Vector2i] = [Vector2i(1280, 800), Vector2i(1600, 900)]
const REF := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const LONG_TITLE := "A single-track section with a long name, sixty-kilogram rails on concrete sleepers, ballasted"
const LONG_PARAMETER := "ballast_shoulder_width_beyond_the_sleeper_end"

var _shell: UiShell


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	IfcSection.clear_class_cache()  # shared by every section: the fake list has one class
	await get_tree().process_frame
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


func _request(method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	if method != "section.get_text":
		return ChecksFakes.envelope("res", {})
	return ChecksFakes.envelope("res", {"section_ref": REF, "name": "single", "title": LONG_TITLE, "mode": "heavy_rail",
		"source": "project", "read_only": false, "text": "",
		"parameters": [{"name": LONG_PARAMETER, "expression": "0.5 m + 0.25 m + 0.125 m", "value": 0.875, "unit": "m"},
			{"name": "trough_width", "expression": "1.2 m", "value": 1.2, "unit": "m"},
			{"name": "rail_mass_per_m", "expression": "60.21 kg/m", "value": 60.21, "unit": "kg/m"},
			{"name": "area", "expression": "123456.789 m^2", "value": 123456.789, "unit": "m^2"}]})


static func _sources() -> Dictionary:
	return {LONG_PARAMETER: {"ref": "Document 7 (2020) art. 4.2", "typical": false, "note": ""},
		"trough_width": {"ref": "", "typical": true, "note": ""}}


func _shell_at(size: Vector2i, preset_id: StringName) -> UiShell:
	get_window().size = size
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(size)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	_shell._settings.set_preset_id(preset_id)
	_shell.apply_preset(preset_id, _shell._settings.panel_opacity())
	await get_tree().process_frame
	await get_tree().process_frame
	return _shell


## The visible controls under `node` that ask for more than `limit` px, by path: what a failure names.
static func _wide(node: Node, limit: float, out: PackedStringArray) -> PackedStringArray:
	for child: Node in node.get_children():
		if child is Control and (child as Control).visible and (child as Control).get_combined_minimum_size().x > limit:
			out.append("%s %.0f" % [child.name, (child as Control).get_combined_minimum_size().x])
			_wide(child, limit, out)
	return out


func test_a_designs_sections_fit_the_inspector_at_1280_and_1600_in_both_presets() -> void:
	for size: Vector2i in SIZES:
		for preset: StringName in [&"engineering", &"sandbox"]:
			var shell := await _shell_at(size, preset)
			var inspector := shell.panel(UiShell.PANEL_INSPECTOR)
			var regions := SectionRegionsPanel.new()
			regions.set_request(_request)
			inspector.body().add_child(regions)
			var region := {"station_from": 0.0, "station_to": 36370.0, "section_ref": REF, "bindings": {},
				"parameter_overrides": {"trough_width": "1.5 m"}, "transition_m": 0.0,
				"parameter_profiles": {"cut_slope": [{"station": 12000.0, "value": "1:1.75"}, {"station": 12030.0, "value": "1:2.25"}]}}
			var sections := [{"name": "single", "source": "project", "section_ref": REF, "title": LONG_TITLE, "mode": "heavy_rail",
				"roles": [], "parameters": [LONG_PARAMETER, "trough_width", "rail_mass_per_m", "area", "cut_slope", "bed_split", "welded_rail"], "sources": _sources()}]
			regions.show_regions("design-e", [region], sections, [], Vector2(0.0, 36370.0))
			regions.set_state({"open": {"cut_slope": true}})
			regions.set_overrides_open(0, true)
			var form := SectionParameterForm.new()
			form.set_request(_request)
			inspector.body().add_child(form)
			form.set_sources(_sources())
			await form.show_section(REF, "design-e")
			for _frame in 4:
				await get_tree().process_frame
			var where := "%s at %dx%d" % [preset, size.x, size.y]
			# The width the card lays its body out in (the scroll's child), and what the body with its margins asks for.
			var bound := inspector.scroll().get_child(0) as Control
			var margin: Control = bound.get_child(0) as Control if bound.get_child_count() > 0 else bound
			var asked := margin.get_combined_minimum_size().x
			assert_float(asked).append_failure_message("%s: the body asks for %.0f px and has %.0f: %s" % [where, asked, bound.size.x,
				", ".join(_wide(inspector.body(), bound.size.x - 24.0, PackedStringArray()))]).is_less_equal(bound.size.x + 0.5)
			assert_bool(inspector.scroll().get_h_scroll_bar().visible).append_failure_message(where).is_false()
			assert_float(inspector.get_global_rect().end.x).append_failure_message(where).is_less_equal(float(size.x) + 0.5)
			# the long texts are cut with an ellipsis and held whole in their tooltips
			var choice := regions.find_child("Section", true, false) as OptionButton
			assert_bool(choice.clip_text).append_failure_message(where).is_true()
			assert_int(choice.text_overrun_behavior).is_equal(TextServer.OVERRUN_TRIM_ELLIPSIS)
			assert_str(choice.tooltip_text).starts_with(LONG_TITLE)
			var caption := form.caption(LONG_PARAMETER)
			assert_int(caption.text_overrun_behavior).is_equal(TextServer.OVERRUN_TRIM_ELLIPSIS)
			assert_str(caption.tooltip_text).starts_with(LONG_PARAMETER)
			# T-321: a table along the track, its graph and its fields, and the two beds at a glance ask for no more either
			var rows := regions.parameters_node(0)
			for group: StringName in SectionParameterGroups.ORDER:
				rows.set_group_open(group, true)
			for _frame in 4:
				await get_tree().process_frame
			assert_object(rows.editor("cut_slope")).append_failure_message(where).is_not_null()
			asked = margin.get_combined_minimum_size().x
			assert_float(asked).append_failure_message("%s with a table: the body asks for %.0f px and has %.0f: %s" % [where, asked, bound.size.x,
				", ".join(_wide(inspector.body(), bound.size.x - 24.0, PackedStringArray()))]).is_less_equal(bound.size.x + 0.5)
			print("T-268 Inspector %s: card %.0f, laid out in %.0f, asked %.0f" % [where, inspector.size.x, bound.size.x, asked])
			_shell.close_dialogs()
			_shell.get_parent().queue_free()
			await get_tree().process_frame


# --- every section the Inspector shows (T-272, F391) ------------------------------------------------------------------------

const _DESIGN_ID := "design-fit"
const LONG_NAME := "Reconstruction of the double-track line between the two terminal stations, second construction section"
const LONG_WORD := "heavy_rail_double_slip_r300_1in9_on_concrete_bearers_with_locks"


func _design_seam(method: String, _params: Dictionary) -> IpcEnvelope:
	match method:
		"entity.get":
			return ChecksFakes.envelope("res", {"id": _DESIGN_ID, "kind": "alignment_design", "variant_id": "v", "lineage": "l", "status": "to_be_removed",
				"stage_id": "s-1", "props": {"classification": {"code": LONG_WORD}, "user": {"width_of_the_formation_shoulder_m": 2.5, "fenced": true}}})
		"entity.props_schema":
			return ChecksFakes.envelope("res", {"kind": "alignment_design", "user_max": 200, "text_max": 500, "key_pattern": "^[A-Za-z]", "sets": [
				{"name": "classification", "fields": ["code", "system"], "free": false},
				{"name": "material", "fields": ["name"], "free": false,
					"specs": {"name": {"type": "choice", "choices": ["Concrete", "Prestressed concrete of the highest strength class, precast"]}}},
				{"name": "user", "fields": [], "free": true}]})
		"stage.list":
			return ChecksFakes.envelope("res", {"stages": [{"id": "s-1", "name": LONG_NAME, "order": 0, "objects": 1}]})
		"design.get":
			return ChecksFakes.envelope("res", {"mode": "heavy_rail", "line_speed_kmh": 120.0, "track_category": "regional", "station_ranges": [[1200.0, 1850.0]]})
		"variant.list":
			return ChecksFakes.envelope("res", {"active": "v", "variants": []})
	return ChecksFakes.envelope("res", {})


func _ifc_seam(method: String, _params: Dictionary) -> IpcEnvelope:
	if method == "ifc.classes":
		return ChecksFakes.envelope("res", {"classes": [{"ifc_class": "IfcReinforcedConcreteTrackElement", "predefined_types": ["DERAILER_AND_BLOCKING_DEVICE"]}]})
	return ChecksFakes.envelope("res", {"entries": [{"id": _DESIGN_ID, "ifc_class": "IfcReinforcedConcreteTrackElement",
		"predefined_type": "DERAILER_AND_BLOCKING_DEVICE", "source": "override", "global_id": "0123456789ABCDEFGHIJKL"}]})


func _corridor_seam(method: String, _params: Dictionary) -> IpcEnvelope:
	match method:
		"corridor.section":
			return ChecksFakes.envelope("res", {"station": 1200.0, "region": 0, "section_ref": REF, "offset": [-3.0, 0.0], "height": [199.2, 199.2],
				"code": ["edge", "axis"], "links": [[0, 1]], "link_code": ["formation"], "link_parameters": [[LONG_PARAMETER]],
				"parameters": {LONG_PARAMETER: 123456.789}, "notes": []})
		"design.get":
			return ChecksFakes.envelope("res", {"section_regions": [{"station_from": 0.0, "station_to": 36370.0, "section_ref": REF,
				"bindings": {}, "parameter_overrides": {}, "transition_m": 0.0}]})
	return await _request(method, _params)


## Puts the subject `kind` on the Inspector, with its addon's section as the editors append it.
func _show_subject(kind: StringName) -> void:
	var panel := _shell.inspector_panel()
	match kind:
		&"project":
			Session.selection().clear()
		&"alignment":
			Session.selection().select(SelectionState.KIND_ALIGNMENT, _DESIGN_ID)
		&"junction":
			Session.selection().select(SelectionState.KIND_JUNCTION, "j-1")
		&"object":
			Session.selection().select(SelectionState.KIND_OBJECT, "o-1")
		&"corridor":
			Session.selection().select_corridor({"design_id": _DESIGN_ID, "station": 1200.0, "link_code": "formation", "region_id": 0,
				"offset": -1.0, "side": -1})
		&"structure":
			Session.selection().select(SelectionState.KIND_STRUCTURE, "b-1")
	for _frame in 6:
		await get_tree().process_frame
	match kind:
		&"junction":
			var junction := JunctionInspectorSection.new()
			panel.content().add_child(junction)
			junction.show_junction({"id": "j-1", "family_name": LONG_WORD, "kind": "turnout", "status": "flagged", "legs": {"branch": "leg-1"},
				"placement": {"main": "main", "station": 123456.789, "kind": "turnout", "hand": "right", "direction": -1, "second": null},
				"reason": {"key": "junction.main_radius_too_small", "args": {"radius": 250.0, "minimum": 300.0}, "message": "too small"}},
				{"leg-1": LONG_NAME})
		&"object":
			var object := ObjectInspectorSection.new()
			panel.content().add_child(object)
			object.show_object({"id": "o-1", "name": LONG_NAME, "flags": ["alignment_missing"], "parameters": {"mast_height_above_the_rail": 9.5},
				"placement": {"kind": "lrs", "s": 123456.789, "y": -3.25, "z": 0.125, "heading_offset": 0.5}},
				{"name": "signal", "parameters": [
					{"name": "mast_height_above_the_rail", "dimension": "length", "default": 7.5, "source": {"ref": "Document 7 (2020) art. 4.2", "typical": true, "note": ""}},
					{"name": "aspect", "dimension": "text", "text": "stop", "max_length": 80,
						"choices": ["stop", "proceed at the line speed and expect the next signal at caution"]}]},
				{"id": "g", "name": LONG_NAME, "spec": {"kind": "array", "s_from": 0.0, "s_to": 36370.0, "side": 1, "offset_y": 3.0, "spacing": 60.0}})
			var road_rule := RuleInspectorSection.new()
			panel.content().add_child(road_rule)
			road_rule.bind(_request)
			road_rule.show_generator({"id": "gen-x", "name": LONG_NAME, "ref": REF, "definition": "layout", "parameters": {}, "flags": [],
				"spec": {"kind": "rule", "rule": REF, "inputs": {"tracks": [{"design": _DESIGN_ID, "s_from": 0.0, "s_to": 36370.0}], "side": 1,
					"road": "road-1"}}}, {"name": "crossing", "kind": "crossing", "mode": "heavy_rail", "sha256": REF, "parameters": []},
				[{"alignment_id": _DESIGN_ID, "name": LONG_NAME, "mode": "heavy_rail"}, {"alignment_id": "road-1", "name": LONG_NAME, "mode": "road_service"}])
			object.show_materials([{"sha256": REF, "name": LONG_NAME}], PackedStringArray(["concrete"]))
		&"corridor":
			var corridor := CorridorInspectorSection.new()
			panel.content().add_child(corridor)
			corridor.set_request(_corridor_seam)
			await corridor.show_place(Session.selection().detail())
		&"structure":
			var structure := StructureInspectorSection.new()
			panel.content().add_child(structure)
			var row := {"id": "b-1", "kind": "bridge", "family_name": LONG_WORD, "s_from": 123400.0, "s_to": 123456.789, "flags": ["structure.station_outside"],
				"parameters": {}}
			structure.show_rows([row])
			structure.open_edit(row, {"name": LONG_WORD, "specs": [
				{"name": "abutment_length_m", "default": 4.0, "low": 1.0, "high": 20.0, "unit": "m"},
				{"name": "width_of_the_walkway_beside_the_outer_rail_m", "default": 0.5, "unit": "m"},
				{"name": "side", "default": 1.0, "choices": [1.0, -1.0]}]})
	for _frame in 6:
		await get_tree().process_frame


static func _text_of(control: Control) -> String:
	if control is Label:
		return (control as Label).text
	if control is OptionButton or control is Button:
		return (control as Button).text
	if control is LinkButton:
		return (control as LinkButton).text
	return ""


## What is cut in the rows under `node`: a control whose edge lies past `right`, and a text wider than its control that neither wraps nor
## ends in an ellipsis with the whole text in its tooltip.
static func _cut(node: Node, right: float, out: PackedStringArray) -> PackedStringArray:
	for child: Node in node.get_children():
		var control := child as Control
		if control == null or not control.is_visible_in_tree():
			continue
		if control.get_global_rect().end.x > right + 0.5:
			out.append("%s ends %.0f px past the card, its least width %.0f px" % [control.name, control.get_global_rect().end.x - right,
				control.get_combined_minimum_size().x])
		var text := _text_of(control)
		var wraps := control is Label and (control as Label).autowrap_mode != TextServer.AUTOWRAP_OFF
		if not text.is_empty() and not wraps and not control is LineEdit:
			var font := control.get_theme_font(&"font")
			var wide := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, control.get_theme_font_size(&"font_size")).x
			var room := control.size.x
			if control is Button:
				room -= control.get_theme_stylebox(&"normal").get_minimum_size().x
			if wide > room + 1.0 and (int(control.get("text_overrun_behavior")) != TextServer.OVERRUN_TRIM_ELLIPSIS
					or not control.tooltip_text.contains(text)):
				out.append("%s cuts \"%s\" (%.0f of %.0f px) without an ellipsis or a tooltip" % [control.name, text.left(40), room, wide])
		_cut(control, right, out)
	return out


func test_every_section_of_the_inspector_fits_its_card_at_1280_and_1600() -> void:
	Session.set_design_request_override(_design_seam)
	for size: Vector2i in SIZES:
		for preset: StringName in [&"engineering", &"sandbox"]:
			var shell := await _shell_at(size, preset)
			Session.replace_project({"project_id": "p-synthetic", "crs": "EPSG:5514", "name": LONG_NAME, "base_point": null,
				"path": "user://%s_%s.coypub" % [LONG_WORD, LONG_WORD], "dirty": false, "alignments": [{"alignment_id": _DESIGN_ID, "name": LONG_NAME,
					"mode": "heavy_rail", "station_start": 0.0, "station_end": 123456.789, "length": 123456.789, "warnings": [LONG_NAME],
					"profile_idealised": true, "derived_tolerance_m": 0.005, "design": true}]}, PackedStringArray([LONG_NAME]))
			var panel := shell.inspector_panel()
			panel.ifc_section().requester = _ifc_seam
			IfcSection.clear_class_cache()
			var card := shell.panel(UiShell.PANEL_INSPECTOR)
			for kind: StringName in [&"project", &"alignment", &"junction", &"object", &"corridor", &"structure"]:
				await _show_subject(kind)
				var where := "%s: %s at %dx%d" % [kind, preset, size.x, size.y]
				assert_int(panel.content().get_child_count()).append_failure_message(where).is_greater(0)
				var bound := card.scroll().get_child(0) as Control
				var found := _cut(panel, bound.get_global_rect().end.x, PackedStringArray())
				assert_array(Array(found)).append_failure_message("%s:\n%s" % [where, "\n".join(found)]).is_empty()
				assert_bool(card.scroll().get_h_scroll_bar().visible).append_failure_message(where).is_false()
			Session.selection().clear()
			_shell.close_dialogs()
			_shell.get_parent().queue_free()
			await get_tree().process_frame
	Session.replace_project({"project_id": "", "crs": null, "base_point": null, "alignments": []}, PackedStringArray())
	await get_tree().process_frame
	Session.set_design_request_override(Callable())

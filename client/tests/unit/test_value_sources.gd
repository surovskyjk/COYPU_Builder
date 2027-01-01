extends GdUnitTestSuite
## Where a value comes from, where a parameter is listed (T-266, contract 3, criterion 4): the section regions panel's override rows and
## the object inspector's parameter rows show the parameter's source as the caption's tooltip, a small "typical" tag for a value no cited
## source gives, and "overridden" when the region's or the object's own value replaces the sourced one; a parameter without a source
## shows neither.
##
## T-268 (contract 3): the section parameter form, the assembly editor and the layout-rule dialog show the same tooltip and tags wherever
## the wire carries a source (`SectionInfo.sources`, `ParameterDTO.source`); a value without one shows no tag.

const REF := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const REFERENCE := "Document 7 (2020) art. 4.2"


func _request(_method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	return ChecksFakes.envelope("res", {})


static func sources() -> Dictionary:
	return {
		"cut_slope": {"ref": REFERENCE, "typical": false, "note": "for a cut in soil"},
		"fill_slope": {"ref": "", "typical": true, "note": ""},
	}


func _regions_panel(overrides: Dictionary) -> SectionRegionsPanel:
	var panel := SectionRegionsPanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_request(_request)
	var region := {"station_from": 0.0, "station_to": 1000.0, "section_ref": REF, "bindings": {}, "parameter_overrides": overrides,
		"transition_m": 0.0}
	var sections := [{"name": "single", "source": "project", "section_ref": REF, "title": "Single", "mode": "heavy_rail", "roles": [],
		"parameters": ["cut_slope", "fill_slope", "berm_every"], "sources": sources()}]
	panel.show_regions("design-e", [region], sections, [], Vector2(0.0, 1000.0))
	panel.set_overrides_open(0, true)
	return panel


func _row(panel: SectionRegionsPanel, parameter: String) -> Control:
	return panel.parameters_node(0).row(parameter)


func test_a_section_parameter_shows_its_source_and_a_typical_tag() -> void:
	var panel := _regions_panel({})
	var cut := _row(panel, "cut_slope")
	var caption := cut.get_node("Row/Caption") as Label
	assert_str(caption.tooltip_text).is_equal("Cut slope\ncut_slope\nSource: %s\nfor a cut in soil" % REFERENCE)
	assert_object(cut.get_node_or_null("State/Typical")).is_null()
	assert_object(cut.get_node_or_null("State/Overridden")).is_null()
	var fill := _row(panel, "fill_slope")
	assert_str((fill.get_node("Row/Caption") as Label).tooltip_text).is_equal("Fill slope\nfill_slope\nTypical value: no cited source gives it")
	assert_str((fill.get_node("State/Typical") as Label).text).is_equal("typical")
	var bare := _row(panel, "berm_every")
	assert_str((bare.get_node("Row/Caption") as Label).tooltip_text).is_equal("Berm every\nberm_every")
	assert_bool((bare.get_node("Row/Caption") as Label).clip_text).append_failure_message("a title is never cut").is_false()
	assert_object(bare.get_node_or_null("State/Typical")).is_null()


func test_a_regions_override_keeps_the_source_marked_overridden() -> void:
	var panel := _regions_panel({"cut_slope": "1:2", "berm_every": "6 m"})
	var cut := _row(panel, "cut_slope")
	var tip := (cut.get_node("Row/Caption") as Label).tooltip_text
	assert_str(tip).starts_with("Cut slope\ncut_slope\nSource: %s" % REFERENCE)
	assert_str(tip).contains("Overridden")
	assert_str((cut.get_node("State/Overridden") as Label).text).is_equal("overridden")
	# an override of a parameter without a source has nothing to keep
	assert_object(_row(panel, "berm_every").get_node_or_null("State/Overridden")).is_null()


func _inspector(own: Dictionary) -> ObjectInspectorSection:
	var section: ObjectInspectorSection = auto_free(ObjectInspectorSection.new())
	add_child(section)
	section.bind(_request)
	var entry := {"name": "km_post", "parameters": [
		{"name": "height", "default": 1.2, "dimension": "length", "text": "1.2 m", "source": {"ref": REFERENCE, "typical": false, "note": ""}},
		{"name": "board", "default": 0.03, "dimension": "length", "text": "30 mm", "source": {"ref": "", "typical": true, "note": ""}},
		{"name": "width", "default": 0.2, "dimension": "length", "text": "0.2 m", "source": null},
	]}
	var object := {"id": "o1", "name": "km post", "placement": {"kind": "lrs", "s": 10.0, "y": 3.0, "z": 0.0, "heading_offset": 0.0},
		"parameters": own}
	section.show_object(object, entry)
	return section


func test_an_objects_parameter_shows_its_source_typical_tag_and_overridden_mark() -> void:
	var section := _inspector({"height": 1.5, "board": 0.03})
	assert_str(section.caption_tooltip("parameter.height")).is_equal(
		"Height\nSource: %s\nOverridden: this value replaces the one the source gives" % REFERENCE)
	var height_row := section.field("parameter.height").get_parent().get_parent()
	assert_str((height_row.get_node("Overridden") as Label).text).is_equal("overridden")
	var board_row := section.field("parameter.board").get_parent().get_parent()
	assert_str((board_row.get_node("Typical") as Label).text).is_equal("typical")
	assert_object(board_row.get_node_or_null("Overridden")).append_failure_message("the object keeps the default").is_null()
	assert_str(section.caption_tooltip("parameter.width")).is_equal("Width")
	assert_int(section.field("parameter.width").get_parent().get_parent().get_child_count()).is_equal(2)


# --- T-268: the section parameter form, the assembly editor and the layout-rule dialog ------------------------------------

func _form_request(method: String, _params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	if method != "section.get_text":
		return ChecksFakes.envelope("res", {})
	return ChecksFakes.envelope("res", {"section_ref": REF, "name": "single", "title": "Single", "mode": "heavy_rail",
		"source": "project", "read_only": false, "text": "",
		"parameters": [{"name": "cut_slope", "expression": "1:1.5", "value": 1.5, "unit": ""},
			{"name": "fill_slope", "expression": "1:2", "value": 2.0, "unit": ""},
			{"name": "berm_every", "expression": "6 m", "value": 6.0, "unit": "m"}]})


func test_the_section_parameter_form_shows_a_parameters_source_and_a_typical_tag() -> void:
	var form := SectionParameterForm.new()
	add_child(form)
	auto_free(form)
	form.set_request(_form_request)
	form.set_sources(sources())
	await form.show_section(REF, "design-e")
	var cut := form.caption("cut_slope")
	assert_str(cut.tooltip_text).is_equal("Cut slope\ncut_slope\nSource: %s\nfor a cut in soil" % REFERENCE)
	assert_object(cut.get_parent().get_node_or_null("../Under/Typical")).is_null()
	var fill := form.caption("fill_slope")
	assert_str(fill.tooltip_text).is_equal("Fill slope\nfill_slope\nTypical value: no cited source gives it")
	assert_str((fill.get_parent().get_node("../Under/Typical") as Label).text).is_equal("typical")
	var bare := form.caption("berm_every")
	assert_str(bare.tooltip_text).is_equal("Berm every\nberm_every")
	assert_object(bare.get_parent().get_node_or_null("../Under/Typical")).is_null()
	assert_object(bare.get_parent().get_node_or_null("../Under/Overridden")).is_null()
	# no sources set: no tag anywhere
	form.set_sources({})
	await form.show_section(REF, "design-e")
	assert_str(form.caption("fill_slope").tooltip_text).is_equal("Fill slope\nfill_slope")
	assert_object(form.caption("fill_slope").get_parent().get_node_or_null("../Under/Typical")).is_null()


const MAST_SHA := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const ASSEMBLY_TEXT := "schema: coypu/assembly/1\nname: mast_set\nparts:\n  - name: mast\n    item: mast_item\n"


func _assembly_request(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	if method != "assembly.preview":
		return ChecksFakes.envelope("res", {})
	var envelope := ChecksFakes.envelope("res", {"seq": params["seq"], "superseded": false, "name": "mast_set",
		"parameters": [{"name": "spacing", "text": "60 m"}, {"name": "reach", "text": "3 m"}, {"name": "plain", "text": "1 m"}],
		"parts": [{"name": "mast", "ref_kind": "item", "ref": "mast_item", "parent": "", "parent_point": "", "own_point": "",
			"rotation_deg": 0.0, "parameters": [{"name": "height", "text": "spacing"}], "line": 4}],
		"instances": [], "points": [], "refusal": null})
	envelope.blobs = {"transforms": PackedFloat32Array(), "points": PackedFloat32Array()}
	return envelope


func _assembly_editor() -> AssemblyEditor:
	var catalogue := LibraryCatalogue.new()
	catalogue.set_entries([
		{"name": "mast_item", "definition": "item", "sha256": MAST_SHA, "attach_points": ["base"], "parameters": [
			{"name": "height", "default": 8.0, "dimension": "length", "text": "8 m", "source": {"ref": REFERENCE, "typical": false, "note": ""}},
			{"name": "board", "default": 0.03, "dimension": "length", "text": "30 mm", "source": {"ref": "", "typical": true, "note": ""}},
			{"name": "width", "default": 0.2, "dimension": "length", "text": "0.2 m", "source": null}]},
		{"name": "mast_set", "definition": "assembly", "sha256": "b".repeat(64), "attach_points": [], "parameters": [
			{"name": "spacing", "default": 60.0, "dimension": "length", "text": "60 m", "source": {"ref": REFERENCE, "typical": false, "note": ""}},
			{"name": "reach", "default": 2.5, "dimension": "length", "text": "2.5 m", "source": {"ref": "", "typical": true, "note": ""}},
			{"name": "plain", "default": 1.0, "dimension": "length", "text": "1 m"}]},
	])
	var editor: AssemblyEditor = auto_free(AssemblyEditor.new(null, catalogue))
	editor.requester = Callable(self, "_assembly_request")
	add_child(editor)
	await editor.open_text(ASSEMBLY_TEXT)
	return editor


static func _grid_row(editor: AssemblyEditor, field_name: String) -> Control:
	return editor.grid().find_child(field_name, true, false).get_parent() as Control


func test_the_assembly_editor_shows_the_sources_of_a_parts_and_its_own_parameters() -> void:
	var editor := await _assembly_editor()
	editor.select_part("mast")
	await get_tree().process_frame
	# passed down from the assembly: the definition's source, overridden; a typical default kept as is; no source, no tag
	var height := _grid_row(editor, "Pass_height").get_parent() as Control
	assert_str((height.get_node("Caption") as Label).tooltip_text).starts_with(
		"height\nSource: %s\nOverridden: this value replaces the one the source gives" % REFERENCE)
	assert_str((height.get_node("Overridden") as Label).text).is_equal("overridden")
	var board := _grid_row(editor, "Pass_board").get_parent() as Control
	assert_str((board.get_node("Typical") as Label).text).is_equal("typical")
	assert_object(board.get_node_or_null("Overridden")).is_null()
	var width := _grid_row(editor, "Pass_width").get_parent() as Control
	assert_str((width.get_node("Caption") as Label).tooltip_text).is_empty()
	assert_object(width.get_node_or_null("Typical")).is_null()
	assert_object(width.get_node_or_null("Overridden")).is_null()
	# the assembly's own: its library entry's sources; a text other than the entry's is overridden
	editor.select_part(AssemblyEditor.ASSEMBLY_ROW)
	await get_tree().process_frame
	var spacing := _grid_row(editor, "Parameter_spacing")
	assert_str((spacing.get_node("Caption") as Label).tooltip_text).is_equal("spacing\nSource: %s" % REFERENCE)
	assert_object(spacing.get_node_or_null("Overridden")).is_null()
	var reach := _grid_row(editor, "Parameter_reach")
	assert_str((reach.get_node("Typical") as Label).text).is_equal("typical")
	assert_str((reach.get_node("Overridden") as Label).text).is_equal("overridden")
	var plain := _grid_row(editor, "Parameter_plain")
	assert_int(plain.get_child_count()).is_equal(2)


func _rule_dialog() -> RuleDialog:
	var rule := {"name": "catenary_heavy_rail", "kind": "catenary", "mode": "heavy_rail", "sha256": "c".repeat(64), "source": "builtin",
		"available": true, "places": {}, "limits": [], "licence": "CC0-1.0", "attribution": "", "description": "",
		"parameters": [
			{"name": "mast_offset", "default": 3.0, "dimension": "length", "text": "3 m", "source": {"ref": REFERENCE, "typical": false, "note": ""}},
			{"name": "contact_height", "default": 5.5, "dimension": "length", "text": "5.5 m", "source": {"ref": "", "typical": true, "note": ""}},
			{"name": "span", "default": 60.0, "dimension": "length", "text": "60 m"}]}
	var dialog: RuleDialog = auto_free(RuleDialog.new())
	add_child(dialog)
	dialog.requester = Callable(self, "_request")
	dialog.open_for("catenary", [rule], [{"alignment_id": "rail-1", "name": "Main line", "mode": "heavy_rail"}], "rail-1")
	return dialog


func test_the_layout_rule_dialog_shows_a_parameters_source_and_marks_a_changed_value_overridden() -> void:
	var dialog := _rule_dialog()
	var offset := dialog.parameter_row("mast_offset")
	assert_str((offset.get_node("Caption") as Label).tooltip_text).is_equal("mast_offset\nSource: %s" % REFERENCE)
	assert_bool((offset.get_node("Overridden") as Label).visible).is_false()
	var field := dialog.field("parameter.mast_offset")
	field.text = "3.75"
	field.text_changed.emit("3.75")
	assert_bool((offset.get_node("Overridden") as Label).visible).is_true()
	assert_str((offset.get_node("Caption") as Label).tooltip_text).contains("Overridden")
	field.text = "3"
	field.text_changed.emit("3")
	assert_bool((offset.get_node("Overridden") as Label).visible).is_false()
	var height := dialog.parameter_row("contact_height")
	assert_str((height.get_node("Typical") as Label).text).is_equal("typical")
	var span := dialog.parameter_row("span")
	assert_str((span.get_node("Caption") as Label).tooltip_text).is_equal("span")
	assert_object(span.get_node_or_null("Typical")).is_null()
	assert_object(span.get_node_or_null("Overridden")).is_null()

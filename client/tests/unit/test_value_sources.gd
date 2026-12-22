extends GdUnitTestSuite
## Where a value comes from, where a parameter is listed (T-266, contract 3, criterion 4): the section regions panel's override rows and
## the object inspector's parameter rows show the parameter's source as the caption's tooltip, a small "typical" tag for a value no cited
## source gives, and "overridden" when the region's or the object's own value replaces the sourced one; a parameter without a source
## shows neither.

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
	return panel.override_field(0, parameter).get_parent() as Control


func test_a_section_parameter_shows_its_source_and_a_typical_tag() -> void:
	var panel := _regions_panel({})
	var cut := _row(panel, "cut_slope")
	var caption := cut.get_node("Caption") as Label
	assert_str(caption.tooltip_text).is_equal("cut_slope\nSource: %s\nfor a cut in soil" % REFERENCE)
	assert_object(cut.get_node_or_null("Typical")).is_null()
	assert_object(cut.get_node_or_null("Overridden")).is_null()
	var fill := _row(panel, "fill_slope")
	assert_str((fill.get_node("Caption") as Label).tooltip_text).is_equal("fill_slope\nTypical value: no cited source gives it")
	assert_str((fill.get_node("Typical") as Label).text).is_equal("typical")
	var bare := _row(panel, "berm_every")
	assert_str((bare.get_node("Caption") as Label).tooltip_text).is_equal("berm_every")
	assert_bool((bare.get_node("Caption") as Label).clip_text).is_true()
	assert_object(bare.get_node_or_null("Typical")).is_null()


func test_a_regions_override_keeps_the_source_marked_overridden() -> void:
	var panel := _regions_panel({"cut_slope": "1:2", "berm_every": "6 m"})
	var cut := _row(panel, "cut_slope")
	var tip := (cut.get_node("Caption") as Label).tooltip_text
	assert_str(tip).starts_with("cut_slope\nSource: %s" % REFERENCE)
	assert_str(tip).contains("Overridden")
	assert_str((cut.get_node("Overridden") as Label).text).is_equal("overridden")
	# an override of a parameter without a source has nothing to keep
	assert_object(_row(panel, "berm_every").get_node_or_null("Overridden")).is_null()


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
	var height_row := section.field("parameter.height").get_parent()
	assert_str((height_row.get_node("Overridden") as Label).text).is_equal("overridden")
	var board_row := section.field("parameter.board").get_parent()
	assert_str((board_row.get_node("Typical") as Label).text).is_equal("typical")
	assert_object(board_row.get_node_or_null("Overridden")).append_failure_message("the object keeps the default").is_null()
	assert_str(section.caption_tooltip("parameter.width")).is_equal("Width")
	assert_int(section.field("parameter.width").get_parent().get_child_count()).is_equal(2)

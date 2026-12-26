extends GdUnitTestSuite
## The regions panel's target picker (T-260, contract 3): what `section.targets` lists, by name. A role offers the derived tracks and
## then every other alignment; a line the section's points follow offers every alignment and every source with lines; "Daylight to"
## offers the terrain stack, the terrain sources and the other designs' surfaces. A choice is one `section.assign` of the whole list.

const DESIGN := "design-t"
const REF := "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"

var _calls: Array = []


func before_test() -> void:
	_calls = []


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	if method != "design.get":  # an edit reads the regions first (T-321)
		_calls.append([method, params.duplicate(true)])
	if method == "section.assign":
		return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 5, "regions": params["regions"]})
	return ChecksFakes.envelope("res", {})


static func _targets() -> Dictionary:
	return {
		"alignments": [{"id": DESIGN, "name": "This line", "kind": "design", "has_level": true, "built": true},
			{"id": "parallel-1", "name": "Track 2", "kind": "design", "has_level": true, "built": true},
			{"id": "imported-1", "name": "Old line", "kind": "alignment", "has_level": true, "built": true}],
		"lines": [{"id": "basemap-1", "name": "Kerb lines", "kind": "basemap", "has_level": false, "built": true}],
		"surfaces": [{"id": "stack", "name": "", "kind": "stack", "has_level": false, "built": true},
			{"id": "terrain-1", "name": "Survey", "kind": "terrain", "has_level": false, "built": true},
			{"id": "other-design", "name": "Road", "kind": "design", "has_level": false, "built": false}],
	}


func _panel() -> SectionRegionsPanel:
	var panel := SectionRegionsPanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_request(_request)
	panel.set_targets(_targets())
	var sections := [{"name": "aimed", "source": "project", "section_ref": REF, "title": "Aimed", "mode": "heavy_rail",
		"roles": ["other_track"], "point_targets": ["kerb", "other_track"], "level_targets": ["platform"]}]
	var region := {"station_from": 0.0, "station_to": 1000.0, "section_ref": REF, "bindings": {"kerb": "basemap-1"},
		"parameter_overrides": {}, "transition_m": 0.0}
	panel.show_regions(DESIGN, [region], sections, [{"id": "parallel-1", "name": "Track 2"}], Vector2(0.0, 1000.0))
	return panel


static func _texts(picker: OptionButton) -> Array:
	var texts: Array = []
	for i in picker.item_count:
		texts.append(picker.get_item_text(i))
	return texts


func test_a_role_offers_the_derived_tracks_then_every_other_alignment() -> void:
	var panel := _panel()
	var picker := panel.find_child("Binding", true, false) as OptionButton
	assert_array(_texts(picker)).is_equal(["(none)", "Track 2", "Old line"])


## A line row per point and level target that is not a role; its picker holds the alignments and the sources with lines, and the
## region's binding is selected. Choosing an alignment binds the name to it.
func test_a_line_row_offers_alignments_and_lines_and_binds_the_choice() -> void:
	var panel := _panel()
	assert_object(panel.find_child("Line_other_track", true, false)).is_null()
	var kerb := panel.find_child("Line_kerb", true, false).get_node("Choice") as OptionButton
	assert_array(_texts(kerb)).is_equal(["(none)", "Track 2", "Old line", "Kerb lines"])
	assert_str(kerb.get_item_text(kerb.selected)).is_equal("Kerb lines")
	var platform := panel.find_child("Line_platform", true, false).get_node("Choice") as OptionButton
	assert_int(platform.selected).is_equal(0)
	platform.select(2)
	platform.item_selected.emit(2)
	await get_tree().process_frame
	assert_dict(_calls[0][1]["regions"][0]["bindings"]).is_equal({"kerb": "basemap-1", "platform": "imported-1"})


## "Daylight to": the stack (selected when the region names none), each terrain source, and each other design's surface, one not built
## yet said so; a choice is the region's `daylight_surface`.
func test_daylight_to_offers_the_stack_the_terrain_sources_and_the_other_designs() -> void:
	var panel := _panel()
	var choice := panel.find_child("DaylightSurface", true, false).get_node("Choice") as OptionButton
	assert_int(choice.item_count).is_equal(3)
	assert_int(choice.selected).is_equal(0)
	assert_str(String(choice.get_item_metadata(0))).is_equal("stack")
	assert_str(choice.get_item_text(1)).is_equal("Survey")
	assert_str(choice.get_item_text(2)).contains("Road")
	assert_str(choice.get_item_text(2)).is_not_equal("Road")
	choice.select(1)
	choice.item_selected.emit(1)
	await get_tree().process_frame
	assert_str(String(_calls[0][1]["regions"][0]["daylight_surface"])).is_equal("terrain-1")


## The pickers list every alignment of the project; a long name, such as a turnout's, does not widen the panel past the Inspector's
## width at 1280 px (the integration of T-257 and T-260 found a 435 px Inspector on scenario 1).
func test_a_long_alignment_name_does_not_widen_the_panel() -> void:
	var panel := _panel()
	var narrow := panel.get_combined_minimum_size().x
	var long_name := "heavy_rail_crossover_r300_1in9 crossover of Track 1 and Track 2 · design"
	var targets := _targets()
	(targets["alignments"] as Array).append({"id": "long-1", "name": long_name, "kind": "design", "has_level": true, "built": true})
	(targets["lines"] as Array).append({"id": "long-2", "name": long_name, "kind": "basemap", "has_level": false, "built": true})
	(targets["surfaces"] as Array).append({"id": "long-3", "name": long_name, "kind": "design", "has_level": false, "built": true})
	panel.set_targets(targets)
	var sections := [{"name": "aimed", "source": "project", "section_ref": REF, "title": "Aimed", "mode": "heavy_rail",
		"roles": ["other_track"], "point_targets": ["kerb", "other_track"], "level_targets": ["platform"]}]
	var region := {"station_from": 0.0, "station_to": 1000.0, "section_ref": REF,
		"bindings": {"kerb": "long-2", "other_track": "long-1"}, "daylight_surface": "long-3", "parameter_overrides": {},
		"transition_m": 0.0}
	panel.show_regions(DESIGN, [region], sections, [{"id": "parallel-1", "name": "Track 2"}], Vector2(0.0, 1000.0))
	var binding := panel.find_child("Binding", true, false) as OptionButton
	assert_str(binding.get_item_text(binding.selected)).is_equal(long_name)
	assert_float(panel.get_combined_minimum_size().x).is_less_equal(maxf(narrow, 300.0))

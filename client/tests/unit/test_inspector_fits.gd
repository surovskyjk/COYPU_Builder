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
				"parameter_overrides": {"trough_width": "1.5 m"}, "transition_m": 0.0}
			var sections := [{"name": "single", "source": "project", "section_ref": REF, "title": LONG_TITLE, "mode": "heavy_rail",
				"roles": [], "parameters": [LONG_PARAMETER, "trough_width", "rail_mass_per_m", "area"], "sources": _sources()}]
			regions.show_regions("design-e", [region], sections, [], Vector2(0.0, 36370.0))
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
			var value := caption.get_parent().get_node("Value") as Label
			assert_int(value.text_overrun_behavior).is_equal(TextServer.OVERRUN_TRIM_ELLIPSIS)
			assert_str(value.tooltip_text).is_equal(value.text)
			print("T-268 Inspector %s: card %.0f, laid out in %.0f, asked %.0f" % [where, inspector.size.x, bound.size.x, asked])
			_shell.close_dialogs()
			_shell.get_parent().queue_free()
			await get_tree().process_frame

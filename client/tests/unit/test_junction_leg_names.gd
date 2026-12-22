extends GdUnitTestSuite
## A junction leg's design is listed by its junction and role (T-264, contract 6): "Turnout 1 · diverging", the junction's kind and its
## number among the junctions of that kind, then the leg's role. The Layers panel lists the leg design by that name, and a design
## that is no leg keeps its own.

const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _MAIN := {"alignment_id": "main", "name": "Main line", "mode": "heavy_rail", "station_start": 0.0, "station_end": 2000.0,
	"length": 2000.0, "warnings": [], "profile_idealised": false}
const _LEG := {"alignment_id": "leg-a", "name": "Main line", "mode": "heavy_rail", "station_start": 0.0, "station_end": 40.0,
	"length": 40.0, "warnings": [], "profile_idealised": false, "design": true}

var _window_size := Vector2i.ZERO


func before_test() -> void:
	_window_size = get_window().size
	Session.layers().define("track", "Track")


func after_test() -> void:
	get_window().size = _window_size
	Session.set_import_coypu_result({})


static func _junctions() -> Array:
	return [
		{"id": "j1", "kind": "turnout", "legs": {"diverging": "leg-a"}},
		{"id": "j2", "kind": "crossover", "legs": {"connecting": "leg-b"}},
		{"id": "j3", "kind": "turnout", "legs": {"diverging": "leg-c"}},
		{"id": "j4", "kind": "double_slip", "legs": {"slip_route": "leg-d", "connecting_2": "leg-e"}},
	]


func test_each_leg_is_named_by_its_junctions_kind_and_number_and_its_role() -> void:
	var names := JunctionEditor.leg_names(_junctions())
	assert_dict(names).is_equal({
		"leg-a": "Turnout 1 · diverging",
		"leg-b": "Crossover 1 · connecting",
		"leg-c": "Turnout 2 · diverging",
		"leg-d": "Double slip 1 · slip route",
		"leg-e": "Double slip 1 · second connecting",
	})
	assert_dict(JunctionEditor.leg_names([])).is_empty()


func test_the_layers_panel_lists_a_leg_design_by_its_leg_name() -> void:
	get_window().size = Vector2i(300, 480)
	Session.set_import_coypu_result({"alignments": [_MAIN, _LEG], "runs": []})
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.size = Vector2(300.0, 480.0)
	add_child(host)
	auto_free(host)
	var panel := LayersPanel.new()
	host.add_child(panel)
	panel.size = Vector2(300.0, 480.0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "leg-a").get_text(0)).is_equal("Main line · design")
	panel.set_leg_names(JunctionEditor.leg_names(_junctions()))
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "leg-a").get_text(0)).is_equal("Turnout 1 · diverging")
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "main").get_text(0)).append_failure_message("a design that is no leg").is_equal("Main line")

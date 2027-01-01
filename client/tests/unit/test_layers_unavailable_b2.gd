extends GdUnitTestSuite
## An unavailable source in the Layers panel (T-156 B2, F60, fix round 1): its row is greyed in the preset's dimmed token, which keeps at least
## 4.5:1 on the unselected, selected and hovered rows in both presets; "unavailable" sits in its own column, so the name is what truncates;
## its eye is disabled and does nothing; its tooltip gives the backend's reason. A provider snapshot's tooltip gives its date and time (UTC).
## The backend answers through the source seam.

const _ENGINEERING := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _SANDBOX := "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"
## The sandbox window's background, which the translucent panels lie over.
const _BACKDROP := Color(0.0667, 0.0863, 0.1137, 1.0)
## The Engineering left dock's fixed width (UiShell DOCK_LEFT_W), the narrowest the Layers panel has there (fix round 1, item 8).
const NARROWEST_DOCK_PX := 280.0
const _REASON := "Its coordinate system is not known, so it cannot be placed. Import it again with the CRS set."

var _replies: Dictionary = {}
var _requested: PackedStringArray = PackedStringArray()


func before_test() -> void:
	_replies = {}
	_requested = PackedStringArray()
	EventBus.source_list_changed.emit()
	Session.set_source_request_override(_seam)
	# The terrain group holds the terrain rows: without its layer the panel builds no row for them.
	Session.layers().define("terrain", "Terrain")
	Session.layers().define("buildings", "Buildings")


func after_test() -> void:
	Session.set_source_request_override(Callable())
	EventBus.source_list_changed.emit()
	Session.set_data_sources([] as Array[Dictionary])
	get_window().size = Vector2i(64, 64)


func _seam(method: String, _params: Dictionary) -> Variant:
	_requested.append(method)
	return _replies.get(method, _res({}))


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _source(id: String, extra: Dictionary) -> Dictionary:
	var entry := {"id": id, "kind": "terrain", "name": "Survey", "format_id": "las", "object_count": 0,
		"imported_at": "2026-12-01", "attribution": "", "licence": "", "surface_model": false, "available": true,
		"shown": true, "resolution_m": 1.0, "read_only": []}
	entry.merge(extra, true)
	return entry


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## A panel in a host with the preset's theme, sized as a dock slot.
func _panel(theme_path: String, width := 300.0) -> LayersPanel:
	get_window().size = Vector2i(int(width), 480)
	var host := Control.new()
	host.theme = load(theme_path) as Theme
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(width, 480.0)
	add_child(host)
	auto_free(host)
	var panel := LayersPanel.new()
	panel.fold_below_px = 0.0
	host.add_child(panel)
	panel.position = Vector2.ZERO
	panel.size = Vector2(width, 480.0)
	await _settle()
	return panel


func _seed(sources: Array) -> void:
	_replies["source.list"] = _res({"sources": sources})
	await Session.fetch_sources()


static func _channel(value: float) -> float:
	return value / 12.92 if value <= 0.03928 else pow((value + 0.055) / 1.055, 2.4)


static func _luminance(colour: Color) -> float:
	return 0.2126 * _channel(colour.r) + 0.7152 * _channel(colour.g) + 0.0722 * _channel(colour.b)


static func _contrast(first: Color, second: Color) -> float:
	var high := maxf(_luminance(first), _luminance(second))
	var low := minf(_luminance(first), _luminance(second))
	return (high + 0.05) / (low + 0.05)


func _eye_button_disabled(item: TreeItem) -> bool:
	for index in item.get_button_count(0):
		if item.get_button_id(0, index) == LayersPanel.EYE_BUTTON_ID:
			return item.is_button_disabled(0, index)
	return false


## A colour laid over another with its alpha, as the panel's translucent style is seen over the backdrop (fix round 1, item 7).
static func _over(top: Color, base: Color) -> Color:
	return Color(top.r * top.a + base.r * (1.0 - top.a), top.g * top.a + base.g * (1.0 - top.a), top.b * top.a + base.b * (1.0 - top.a), 1.0)


## The Tree's own hover and selection styles, as the Tree resolves them: the preset's, or the default theme's where the preset has none
## (`hovered` is white at 7 % alpha there, and `hovered_selected` white at 40 % over a selected row).
static func _tree_style_colour(tree: Tree, style_name: String) -> Color:
	return (tree.get_theme_stylebox(style_name, "Tree") as StyleBoxFlat).bg_color


## The dimmed text keeps 4.5:1 on the unselected, the selected, the hovered and the hovered-selected row in both presets, measured against
## the hover and selection styles the Tree draws (fix round 1, item 7). Known limit (T-156 B2, fix round 2, S7): the Sandbox card is 0.72 opaque
## by default, and this figure models it over the window's dark colour. Over a bright scene behind the card the selected row can fall below 4.5:1.
func test_an_unavailable_row_is_greyed_with_at_least_4_5_to_1_on_every_row_state_in_both_presets() -> void:
	for theme_path: String in [_ENGINEERING, _SANDBOX]:
		await _seed([_source("t-cutting", {"available": false, "unavailable_reason": _REASON})])
		var panel := await _panel(theme_path)
		var row := panel.row(LayersPanel.ROW_SOURCE, "t-cutting")
		var tree := panel.get_node("Tree") as Tree
		var theme := load(theme_path) as Theme
		var dimmed := theme.get_color("dimmed", "LayersPanel")
		var backdrop := Color.WHITE if theme_path == _ENGINEERING else _BACKDROP
		var base := _over((theme.get_stylebox("panel", "PanelContainer") as StyleBoxFlat).bg_color, backdrop)
		var selected := _over(_tree_style_colour(tree, "selected"), base)
		var hovered := _over(_tree_style_colour(tree, "hovered"), base)
		# A hovered selected row draws its hovered_selected style in place of the selected one, over the card (measured on the Tree's
		# pixels: a white 40 % hovered_selected over a white card is white, not white over the selection).
		var hovered_selected := _over(_tree_style_colour(tree, "hovered_selected"), base)
		assert_that(row.get_custom_color(0)).append_failure_message(theme_path).is_equal(dimmed)
		assert_that(row.get_custom_color(1)).append_failure_message(theme_path + " (column 1)").is_equal(dimmed)
		for state: Array in [["unselected", base], ["selected", selected], ["hovered", hovered], ["hovered and selected", hovered_selected]]:
			var ratio := _contrast(dimmed, state[1] as Color)
			assert_float(ratio).append_failure_message("%s %s: %.2f:1" % [theme_path, state[0], ratio]).is_greater_equal(4.5)
		assert_str(row.get_text(0)).is_equal("Survey")
		assert_str(row.get_text(1)).is_equal("unavailable")
		assert_bool(_eye_button_disabled(row)).is_true()
		panel.queue_free()
		await _settle()


## The hover and selection styles are pinned (fix round 2, S8): a selected row keeps its highlight while it is hovered, so hovered_selected is the
## selected style; an unselected row under the pointer has a fill that is visible against the panel (at least 1.1:1); and the Tree's own normal text
## keeps 4.5:1 on that hover fill and on the hovered selection, in both presets.
func test_the_hover_styles_keep_the_selection_visible_and_the_text_readable_in_both_presets() -> void:
	for theme_path: String in [_ENGINEERING, _SANDBOX]:
		await _seed([_source("t-coarse", {"name": "Coarse"})])
		var panel := await _panel(theme_path)
		var tree := panel.get_node("Tree") as Tree
		var theme := load(theme_path) as Theme
		var backdrop := Color.WHITE if theme_path == _ENGINEERING else _BACKDROP
		var base := _over((theme.get_stylebox("panel", "PanelContainer") as StyleBoxFlat).bg_color, backdrop)
		assert_that(_tree_style_colour(tree, "hovered_selected")).append_failure_message(theme_path + ": a hovered selected row loses its highlight") \
			.is_equal(_tree_style_colour(tree, "selected"))
		var hovered := _over(_tree_style_colour(tree, "hovered"), base)
		var fill_contrast := _contrast(hovered, base)
		assert_float(fill_contrast).append_failure_message("%s: the hover fill is %.2f:1 against the panel" % [theme_path, fill_contrast]) \
			.is_greater_equal(1.1)
		var normal := theme.get_color("font_color", "Tree")
		var hovered_selected := _over(_tree_style_colour(tree, "hovered_selected"), base)
		for state: Array in [["hovered", hovered], ["hovered and selected", hovered_selected]]:
			var ratio := _contrast(normal, state[1] as Color)
			assert_float(ratio).append_failure_message("%s normal text on %s: %.2f:1" % [theme_path, state[0], ratio]).is_greater_equal(4.5)
		panel.queue_free()
		await _settle()


## The word "unavailable" takes its column's width only while such a row is drawn, and the columns give it back once the last unavailable
## source is repaired: after the repair the rows look as they did before any source was unavailable, with the eye where it was (fix round 2, S1).
func test_the_word_column_gives_its_width_back_once_the_last_unavailable_source_is_repaired() -> void:
	for theme_path: String in [_ENGINEERING, _SANDBOX]:
		var label := theme_path.get_file()
		await _seed([_source("t-cutting", {"name": "Cutting"}), _source("t-coarse", {"name": "Coarse survey"})])
		var panel := await _panel(theme_path)
		await _settle()
		var tree := panel.get_node("Tree") as Tree
		var none_col0 := tree.get_column_width(0)
		var none_col1 := tree.get_column_width(1)
		var none_eye := _eye_x(panel, panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
		assert_int(none_eye).append_failure_message(label + ": no eye on the available row").is_greater(0)
		await _seed([_source("t-cutting", {"available": false, "unavailable_reason": _REASON, "name": "Cutting"}),
			_source("t-coarse", {"name": "Coarse survey"})])
		await _settle()
		var needed := tree.get_theme_font("font").get_string_size("unavailable", HORIZONTAL_ALIGNMENT_LEFT, -1.0,
			tree.get_theme_font_size("font_size")).x
		var with_col0 := tree.get_column_width(0)
		var with_col1 := tree.get_column_width(1)
		assert_float(float(with_col1)).append_failure_message(label + ": the word column is wider than the word needs") \
			.is_less_equal(needed + 13.0)
		assert_float(float(none_col0 - with_col0)).append_failure_message(label + ": the available rows lose more than the word needs") \
			.is_less_equal(float(with_col1 - none_col1) + 1.0)
		await _seed([_source("t-cutting", {"name": "Cutting"}), _source("t-coarse", {"name": "Coarse survey"})])
		await _settle()
		assert_int(tree.get_column_width(0)).append_failure_message(label + ": column 0 did not come back").is_equal(none_col0)
		assert_int(tree.get_column_width(1)).append_failure_message(label + ": column 1 did not come back").is_equal(none_col1)
		assert_int(_eye_x(panel, panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))).append_failure_message(label + ": the eye moved") \
			.is_equal(none_eye)
		panel.queue_free()
		await _settle()


## The x of a row's eye, from the right edge of its cell inwards: the first x at which the tree reports the row's eye (-1 when there is none).
func _eye_x(panel: LayersPanel, item: TreeItem) -> int:
	var tree := panel.tree()
	var area := tree.get_item_area_rect(item, 0)
	var y := int(area.get_center().y)
	for x in range(int(area.end.x) - 1, int(area.position.x), -1):
		var local := Vector2i(x, y)
		if tree.get_item_at_position(local) == item and tree.get_button_id_at_position(local) == LayersPanel.EYE_BUTTON_ID:
			return x
	return -1


## At the shell's real narrowest Layers width the name is the part that truncates: the word "unavailable" keeps its full width in column 1
## (item 8). Engineering docks the Layers panel at its fixed dock width; Sandbox floats a card, which narrows no further than 260 px.
func test_at_the_narrowest_dock_width_the_word_unavailable_is_never_cut_in_both_presets() -> void:
	for theme_path: String in [_ENGINEERING, _SANDBOX]:
		await _seed([_source("t-cutting", {"available": false, "unavailable_reason": _REASON, "name": "A very long survey name for the test"})])
		var narrowest := NARROWEST_DOCK_PX if theme_path == _ENGINEERING else UiShell.floating_card_width(0.0)
		var panel := await _panel(theme_path, narrowest)
		var row := panel.row(LayersPanel.ROW_SOURCE, "t-cutting")
		var tree := panel.get_node("Tree") as Tree
		var font := tree.get_theme_font("font")
		var size_px := tree.get_theme_font_size("font_size")
		var needed := font.get_string_size("unavailable", HORIZONTAL_ALIGNMENT_LEFT, -1.0, size_px).x
		var word_column := float(tree.get_column_width(1))
		assert_float(word_column).append_failure_message("%s: column 1 is %.1f, needs %.1f" % [theme_path, word_column, needed]) \
			.is_greater_equal(needed)
		assert_float(float(tree.get_column_width(0))).is_less(font.get_string_size(row.get_text(0), HORIZONTAL_ALIGNMENT_LEFT, -1.0, size_px).x)
		panel.queue_free()
		await _settle()


func test_the_tooltip_gives_the_backends_reason_and_an_available_row_has_no_suffix() -> void:
	await _seed([
		_source("t-cutting", {"available": false, "unavailable_reason": _REASON}),
		_source("t-coarse", {"name": "Coarse"}),
	])
	var panel := await _panel(_ENGINEERING)
	var cutting := panel.row(LayersPanel.ROW_SOURCE, "t-cutting")
	assert_str(cutting.get_tooltip_text(0)).is_equal("Survey\nResolution 1.00 m\n" + _REASON)
	# The word gives the same tooltip as the name, so the reason shows over either column (fix round 2, S9).
	assert_str(cutting.get_tooltip_text(1)).is_equal(cutting.get_tooltip_text(0))
	var coarse := panel.row(LayersPanel.ROW_SOURCE, "t-coarse")
	assert_str(coarse.get_text(0)).is_equal("Coarse")
	assert_bool(_eye_button_disabled(coarse)).is_false()


func test_an_unavailable_source_has_no_eye_to_act_on() -> void:
	await _seed([_source("t-cutting", {"available": false, "unavailable_reason": _REASON})])
	var panel := await _panel(_ENGINEERING)
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-cutting"))
	await _settle()
	assert_bool(_requested.has("source.update")).is_false()


func test_a_provider_snapshot_shows_its_date_in_the_tooltip_with_its_time() -> void:
	await _seed([_source("b-osm", {"kind": "buildings", "name": "OpenStreetMap", "provider_id": "osm-overpass", "provider_name": "OpenStreetMap",
		"fetched_at": "2026-12-06T14:03:22Z", "resolution_m": null})])
	var panel := await _panel(_ENGINEERING)
	var row := panel.row(LayersPanel.ROW_SOURCE, "b-osm")
	assert_str(row.get_tooltip_text(0)).contains("OpenStreetMap data of 2026-12-06 (fetched at 14:03 UTC)")


func test_a_snapshot_with_an_unreadable_time_gives_no_date_line() -> void:
	await _seed([_source("b-osm", {"kind": "buildings", "name": "OpenStreetMap", "provider_id": "osm-overpass",
		"fetched_at": "2026-02-30T14:03:22Z", "resolution_m": null})])
	var panel := await _panel(_ENGINEERING)
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "b-osm").get_tooltip_text(0)).not_contains("data of")

extends GdUnitTestSuite
## The attribution of the context sources in the shell (T-155 Part C): the status text names OpenStreetMap, only an OpenStreetMap
## source carries the copyright link, and its press opens the client's constant through the seam. The shell is the real scene.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _opened: Array = []


func before_test() -> void:
	_opened = []
	UiShell.open_url_seam = func(url: String) -> void: _opened.append(url)
	Session.set_data_sources([] as Array[Dictionary])  # an earlier suite's ground would stand in the list too


func after_test() -> void:
	UiShell.open_url_seam = Callable()
	Session.set_context_data_sources([] as Array[Dictionary])


static func _osm_entry() -> Dictionary:
	return {
		"source_id": "osm", "kind": "buildings", "name": "Synthetic OSM", "attribution": "", "notices": PackedStringArray(),
		"licence": "ODbL", "overlay_index": -1, "link": ContextField.OSM_COPYRIGHT_URL,
	}  # fmt: skip


static func _plain_entry() -> Dictionary:
	return {
		"source_id": "water", "kind": "water", "name": "Synthetic water", "attribution": "", "notices": PackedStringArray(),
		"licence": "", "overlay_index": -1,
	}  # fmt: skip


func _make_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


func _links(shell: UiShell) -> Array:
	return shell.data_sources_popover().find_children("*", "LinkButton", true, false)


func test_an_osm_entry_adds_its_attribution_once_and_no_other_entry_does() -> void:
	var summary := UiShell.attribution_summary([_osm_entry()])
	assert_str(summary).is_equal("© OpenStreetMap contributors")
	var named := _osm_entry()
	named["attribution"] = "© OpenStreetMap contributors"
	assert_str(UiShell.attribution_summary([named])).is_equal("© OpenStreetMap contributors")
	assert_str(UiShell.attribution_summary([_plain_entry()])).is_equal("1 data source")


func test_only_the_exact_osm_link_marks_a_source_as_osm() -> void:
	assert_bool(UiShell.has_osm_source([_osm_entry()])).is_true()
	assert_bool(UiShell.has_osm_source([_plain_entry()])).is_false()
	var other := _plain_entry()
	other["link"] = "https://example.invalid/copyright"
	assert_bool(UiShell.has_osm_source([other])).is_false()
	assert_bool(UiShell.has_osm_source([])).is_false()


func test_the_open_url_seam_receives_the_url_it_is_given() -> void:
	UiShell.open_url(ContextField.OSM_COPYRIGHT_URL)
	assert_array(_opened).is_equal([ContextField.OSM_COPYRIGHT_URL])


func test_the_status_text_names_openstreetmap_when_an_osm_source_is_in_view() -> void:
	var shell := await _make_shell()
	Session.set_context_data_sources([_osm_entry()] as Array[Dictionary])
	await get_tree().process_frame
	assert_str(shell.attribution_button().text).contains("© OpenStreetMap contributors")
	shell.close_data_sources()


func test_the_popover_offers_the_copyright_link_for_an_osm_source_and_its_press_opens_the_constant() -> void:
	var shell := await _make_shell()
	Session.set_context_data_sources([_osm_entry()] as Array[Dictionary])
	await get_tree().process_frame
	var links := _links(shell)
	assert_int(links.size()).is_equal(1)
	var link := links[0] as LinkButton
	assert_str(link.text).is_equal("OpenStreetMap copyright and licence")
	assert_str(link.tooltip_text).is_equal(ContextField.OSM_COPYRIGHT_URL)
	link.pressed.emit()
	assert_array(_opened).is_equal([ContextField.OSM_COPYRIGHT_URL])
	shell.close_data_sources()


## F08: the status text is the literal credit the licence asks for, not whatever the constant is set to.
func test_the_osm_credit_is_the_literal_openstreetmap_text() -> void:
	assert_str(ContextField.osm_attribution()).is_equal("© OpenStreetMap contributors")


## U04: only the exact copyright constant gives a link. Another URL on an entry gives no link, however it is written.
func test_the_popover_shows_the_link_only_for_the_copyright_constant() -> void:
	var shell := await _make_shell()
	var other := _osm_entry()
	other["link"] = "https://example.invalid/copyright"
	Session.set_context_data_sources([other] as Array[Dictionary])
	await get_tree().process_frame
	assert_int(_links(shell).size()).is_equal(0)
	shell.close_data_sources()


## S3: an OpenStreetMap entry with no attribution text of its own shows the status bar's credit, not the "no attribution" line.
func test_an_osm_entry_without_its_own_text_shows_the_osm_credit_in_the_popover() -> void:
	assert_str(UiShell.popover_text(_osm_entry())).is_equal("© OpenStreetMap contributors")
	assert_str(UiShell.popover_text(_plain_entry())).is_equal("")
	var own := _osm_entry()
	own["attribution"] = "Own text"
	assert_str(UiShell.popover_text(own)).is_equal("Own text")
	var shell := await _make_shell()
	Session.set_context_data_sources([_osm_entry()] as Array[Dictionary])
	await get_tree().process_frame
	var texts: Array = []
	for label: Label in shell.data_sources_popover().find_children("*", "Label", true, false):
		texts.append(label.text)
	assert_bool(texts.has("© OpenStreetMap contributors")).is_true()
	assert_bool(texts.has("No attribution recorded for this file.")).is_false()
	shell.close_data_sources()


## S4: the popover lists terrain, imagery, buildings, vegetation, then water, and by name within a kind, case-insensitively. The
## session's own order is kept.
func test_the_popover_orders_its_entries_by_kind_then_name_and_the_session_keeps_its_order() -> void:
	var entries: Array[Dictionary] = [
		_named("water", "water", "Lake"), _named("vegetation", "vegetation", "woods"), _named("buildings", "buildings", "Houses"),
		_named("imagery", "imagery", "Orthophoto"), _named("terrain", "terrain", "Cutting"), _named("buildings2", "buildings", "barns"),
	]
	var names: Array = []
	for entry: Dictionary in UiShell.popover_order(entries):
		names.append(String(entry["name"]))
	assert_array(names).is_equal(["Cutting", "Orthophoto", "barns", "Houses", "woods", "Lake"])
	assert_str(String(entries[0]["name"])).is_equal("Lake")


static func _named(id: String, kind: String, name: String) -> Dictionary:
	return {"source_id": id, "kind": kind, "name": name, "attribution": "", "notices": PackedStringArray(), "licence": "", "overlay_index": -1}


## S4: the popover texts name every kind of source in view.
func test_the_popover_texts_name_terrain_imagery_buildings_vegetation_and_water() -> void:
	var shell := await _make_shell()
	Session.set_context_data_sources([] as Array[Dictionary])
	await get_tree().process_frame
	var hints := PackedStringArray()
	for label in shell.data_sources_popover().find_children("*", "Label", true, false):
		hints.append((label as Label).text)
	assert_bool(hints.has("Where the terrain, imagery, buildings, vegetation and water on screen come from.")).is_true()
	assert_bool(shell.popover_texts().has("Nothing imported is shown, so there are no sources to list.")).is_true()
	Session.set_context_data_sources([_osm_entry()] as Array[Dictionary])
	await get_tree().process_frame
	var tooltips := PackedStringArray()
	for node in shell.status_bar().find_children("*", "Control", true, false):
		tooltips.append((node as Control).tooltip_text)
	var shows_click := false
	for tip in tooltips:
		shows_click = shows_click or tip.contains("Click to see where the terrain, imagery, buildings, vegetation and water come from.")
	assert_bool(shows_click).is_true()
	shell.close_data_sources()


static func _lin(value: float) -> float:
	return value / 12.92 if value <= 0.03928 else pow((value + 0.055) / 1.055, 2.4)


static func _luminance(colour: Color) -> float:
	return 0.2126 * _lin(colour.r) + 0.7152 * _lin(colour.g) + 0.0722 * _lin(colour.b)


static func _contrast(a: Color, b: Color) -> float:
	var la := _luminance(a)
	var lb := _luminance(b)
	return (maxf(la, lb) + 0.05) / (minf(la, lb) + 0.05)


## S2: in each preset the link's resolved font colour, in every state, has a contrast of at least 4.5 against the popover's panel.
func test_the_link_reads_on_the_popover_panel_in_both_presets() -> void:
	for path: String in ["res://addons/coypu_shell/ui/theme/engineering_theme.tres", "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"]:
		var theme := load(path) as Theme
		assert_object(theme).append_failure_message("the theme %s loads" % path).is_not_null()
		var popup := PopupPanel.new()
		popup.theme = theme
		add_child(popup)
		var panel := popup.get_theme_stylebox("panel") as StyleBoxFlat
		assert_object(panel).append_failure_message("the popover panel of %s is a flat box" % path).is_not_null()
		var background := Color(panel.bg_color.r, panel.bg_color.g, panel.bg_color.b, 1.0)
		var link := LinkButton.new()
		popup.add_child(link)
		for colour_name: StringName in [&"font_color", &"font_focus_color", &"font_hover_color", &"font_pressed_color", &"font_hover_pressed_color"]:
			var colour := link.get_theme_color(colour_name)
			assert_float(_contrast(colour, background)).append_failure_message(
				"%s link %s is %.2f:1 on the panel" % [path, colour_name, _contrast(colour, background)]
			).is_greater_equal(4.5)
		popup.queue_free()


func test_a_context_source_without_the_osm_link_gets_no_link_and_no_osm_text() -> void:
	var shell := await _make_shell()
	Session.set_context_data_sources([_plain_entry()] as Array[Dictionary])
	await get_tree().process_frame
	assert_int(_links(shell).size()).is_equal(0)
	assert_str(shell.attribution_button().text).not_contains("OpenStreetMap")
	shell.close_data_sources()

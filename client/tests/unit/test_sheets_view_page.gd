extends GdUnitTestSuite
## The Sheets page in the 3D view's place (T-221 A, contract 3) in the real shell, against a stub backend: while the page is shown the
## 3D view is hidden and its SubViewport renders nothing (so nothing drawn in it shows: the base-map labels, the readout card, the Output
## and Measure panels), the Diagnostics legend and the side cards floating over the view are hidden, the view keys do not act, and the
## page holds the view's focus region; `&"world"` restores every one of them. The ribbon's Sheets command toggles the page and its
## check; the Drawings tab is last; in Sandbox the page is full-bleed and Fit frames the paper in the free part of the view. The page
## parts' widths are printed for both presets at 1280 × 800 and 1600 × 900.

const SIZES: Array[Vector2] = [Vector2(1280.0, 800.0), Vector2(1600.0, 900.0)]
const _FONT_DIR := "../backend/packages/io-drawings/src/coypu_io_drawings/fonts"
const _CARD := &"t221_side_card"

var _window_size := Vector2i.ZERO


func before_test() -> void:
	_window_size = get_window().size


func after_test() -> void:
	get_window().size = _window_size


func _envelope(type: String, result: Variant, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.blobs = blobs
	return envelope


## The stub backend: one set of one sheet whose composition is the golden one.
func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	match method:
		"sheet_set.list":
			return _envelope("res", {"sets": [{"id": "set-1", "name": "Kralupy", "fields": {}, "sheets": [
				{"id": "s-1", "number": 1, "title": "Plan 1", "position": 0, "template": "t", "template_name": "A1", "viewports": 2,
					"stale": false}]}]})
		"drawing.compose":
			var golden := GoldenLoader.load_golden("sheet_composition")
			var points := PackedFloat32Array()
			for point: Variant in golden["points"]:
				points.append(float(point[0]))
				points.append(float(point[1]))
			var blobs := {"points": points}
			var result: Dictionary = golden["composition"]
			for index in (result["images"] as Array).size():
				blobs[String(result["images"][index]["blob"])] = Marshalls.base64_to_raw(String(golden["images"][index]))
			return _envelope("res", result, blobs)
		"drawing.font":
			var file := "NotoSans-Regular.ttf" if String(params["face"]) == "regular" else "NotoSans-Bold.ttf"
			var path := ProjectSettings.globalize_path("res://").path_join(_FONT_DIR).path_join(file).simplify_path()
			return _envelope("res", {}, {"font": FileAccess.get_file_as_bytes(path)})
		"drawing.templates":
			return _envelope("res", {"templates": []})
	return _envelope("res", {})


## A shell at `size` with the Sheets editor on it, and a side card that floats over the view in Sandbox. Returns [host, shell, editor].
func _shell(size: Vector2) -> Array:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var editor := SheetsEditor.new()
	editor.session().set_request_override(_stub)
	host.add_child(editor)
	editor.setup(null, null, shell)
	shell.ribbon().command_invoked.connect(editor.on_command)
	var dock := DockPanel.create(_CARD, "Card", "")
	dock.visible = false
	host.add_child(dock)
	shell.side_cards().add(_CARD, dock, SideCards.Column.LEFT, {"size": Vector2(300.0, 200.0)})
	await get_tree().process_frame
	return [host, shell, editor]


func _frames(count := 4) -> void:
	for frame in count:
		await get_tree().process_frame


## The SubViewport of the 3D view, with a Control in it standing for every overlay drawn in the view (the base-map labels, the readout
## card, the Output and Measure panels are children of this SubViewport in the scene).
static func _sub_viewport(shell: UiShell) -> SubViewport:
	for child: Node in shell.view_container().get_children():
		if child is SubViewport:
			return child
	return null


func test_while_the_page_is_shown_the_view_and_everything_over_it_are_hidden_and_world_restores_them() -> void:
	var made := await _shell(SIZES[0])
	var shell: UiShell = made[1]
	var editor: SheetsEditor = made[2]
	shell.apply_preset(&"sandbox")
	shell.side_cards().set_shown(_CARD, true)
	shell.show_diagnostics_legend(true, &"speed", &"absolute", Vector2(0.0, 120.0), 0.0)
	var world := _sub_viewport(shell)
	var overlay := Label.new()
	world.add_child(overlay)
	await _frames()
	var dock := shell.side_cards().shown(SideCards.Column.LEFT)[0]["dock"] as DockPanel
	assert_bool(shell.view_container().is_visible_in_tree()).is_true()
	assert_int(world.render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	assert_bool(shell.diagnostics_legend().visible).is_true()
	assert_bool(dock.visible).is_true()
	shell.focus_regions().focus(UiShell.REGION_VIEW)
	assert_bool(shell._view_keys_allowed()).is_true()

	editor.on_command(Ribbon.CMD_SHEETS)
	await _frames()
	assert_str(String(shell.shown_view_page())).is_equal("sheets")
	assert_bool(editor.page().is_visible_in_tree()).is_true()
	assert_bool(shell.ribbon().is_checked(Ribbon.CMD_SHEETS)).is_true()
	# The view and what is drawn in it.
	assert_bool(shell.view_container().visible).is_false()
	assert_bool(shell.view_container().is_ancestor_of(overlay)).is_true()
	assert_int(world.render_target_update_mode).is_equal(SubViewport.UPDATE_DISABLED)
	# What floats over the view.
	assert_bool(shell.diagnostics_legend().visible).is_false()
	assert_bool(dock.visible).is_false()
	# A relayout (a resize) keeps them hidden, and the legend stays hidden when Diagnostics asks for it again.
	shell.show_diagnostics_legend(true, &"speed", &"absolute", Vector2(0.0, 120.0), 0.0)
	shell._relayout()
	assert_bool(shell.diagnostics_legend().visible).is_false()
	assert_bool(dock.visible).is_false()
	# The keys: the page holds the view region, and the view keys and the source keys do not act on it.
	assert_str(String(shell.focus_regions().current())).is_equal(String(UiShell.REGION_VIEW))
	assert_bool(shell._view_keys_allowed()).is_false()
	assert_bool(shell._source_keys_allowed()).is_false()
	var v_key := InputEventKey.new()
	v_key.keycode = KEY_V
	v_key.physical_keycode = KEY_V
	v_key.pressed = true
	assert_bool(shell._view_key(v_key)).is_false()
	assert_bool(editor.session().is_page_shown()).is_true()

	shell.show_view_page(UiShell.WORLD_PAGE)
	await _frames()
	assert_bool(editor.page().visible).is_false()
	assert_bool(shell.view_container().is_visible_in_tree()).is_true()
	assert_int(world.render_target_update_mode).is_equal(SubViewport.UPDATE_ALWAYS)
	assert_bool(shell.diagnostics_legend().visible).is_true()
	assert_bool(dock.visible).is_true()
	shell.focus_regions().focus(UiShell.REGION_VIEW)
	assert_bool(shell._view_keys_allowed()).is_true()
	assert_bool(shell.ribbon().is_checked(Ribbon.CMD_SHEETS)).is_false()
	assert_bool(editor.session().is_page_shown()).is_false()
	shell.show_diagnostics_legend(false, &"speed", &"absolute", Vector2.ZERO, 0.0)


func test_the_sheets_command_toggles_the_page_and_the_drawings_tab_is_last() -> void:
	var made := await _shell(SIZES[1])
	var shell: UiShell = made[1]
	var editor: SheetsEditor = made[2]
	assert_str(String(Ribbon.TAB_ORDER.back())).is_equal("drawings")
	shell.ribbon().command_invoked.emit(Ribbon.CMD_SHEETS)
	await _frames()
	assert_bool(editor.is_page_shown()).is_true()
	shell.ribbon().command_invoked.emit(Ribbon.CMD_SHEETS)
	await _frames()
	assert_bool(editor.is_page_shown()).is_false()
	assert_str(String(shell.shown_view_page())).is_equal(String(UiShell.WORLD_PAGE))


func test_the_page_takes_the_views_rectangle_and_fit_frames_the_paper_in_the_free_view_in_both_presets() -> void:
	for size: Vector2 in SIZES:
		var made := await _shell(size)
		var host: Control = made[0]
		var shell: UiShell = made[1]
		var editor: SheetsEditor = made[2]
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			await _frames()
			editor.show_sheet("s-1")
			for frame in 30:
				await get_tree().process_frame
				if editor.page().canvas().has_sheet():
					break
			await _frames()
			var page := editor.page()
			var where := "%s at %dx%d" % [preset, int(size.x), int(size.y)]
			assert_bool(page.canvas().has_sheet()).append_failure_message(where).is_true()
			assert_that(page.get_global_rect()).append_failure_message(where).is_equal(shell.view_rect())
			if preset == &"sandbox":
				assert_that(page.get_global_rect()).append_failure_message(where).is_equal(Rect2(Vector2.ZERO, size))
			page.canvas().fit()
			# The free view rectangle is in the view's own pixels; the page and its parts are compared in the window's.
			var free := Rect2(shell.free_view_rect().position + shell.view_rect().position, shell.free_view_rect().size)
			var paper := Rect2(page.canvas().get_global_rect().position + page.canvas().pan(), page.canvas().paper_size() * page.canvas().zoom())
			assert_bool(free.grow(0.5).encloses(paper)).append_failure_message("%s: paper %s outside the free view %s" % [where, paper, free]).is_true()
			for part: Control in [page.side_panel(), page.toolbar(), page.strip()]:
				var rect := part.get_global_rect()
				assert_bool(free.grow(0.5).encloses(rect)).append_failure_message("%s: %s %s outside %s" % [where, part.name, rect, free]).is_true()
				assert_bool(rect.grow(-0.5).intersects(paper.grow(-0.5))).append_failure_message("%s: %s over the paper" % [where, part.name]).is_false()
			# T-268 (F359): the list's width leaves the toolbar room for all its buttons
			var toolbar_least := page.toolbar().get_combined_minimum_size().x
			assert_float(toolbar_least).append_failure_message("%s: the toolbar needs %.0f px" % [where, toolbar_least]) \
				.is_less_equal(page.canvas_fit_area().size.x + 0.5)
			print("T-221 A page parts %s: view %s, free %s, list %.0f wide, canvas fit area %.0f x %.0f, toolbar %.0f (least %.0f), strip %.0f x %.0f" % [
				where, shell.view_rect(), free, page.side_panel().size.x, page.canvas_fit_area().size.x, page.canvas_fit_area().size.y,
				page.toolbar().size.x, toolbar_least, page.strip().size.x, page.strip().size.y])
			shell.show_view_page(UiShell.WORLD_PAGE)
			await _frames()
		host.queue_free()
		await get_tree().process_frame


## F359 (T-284): in the real shell at 1280 px, in both presets, a generated sheet's row shows at least 24 characters of its name, and a
## width dragged in the shell is kept in the settings.
func test_at_1280_px_24_characters_of_a_generated_sheets_name_are_readable() -> void:
	var made := await _shell(SIZES[0])
	var shell: UiShell = made[1]
	var editor: SheetsEditor = made[2]
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		editor.show_sheet("s-1")
		await _frames(6)
		var list := editor.page().sheet_list()
		var font := list.get_theme_font(&"font")
		var font_size := list.get_theme_font_size(&"font_size")
		# A set of 24 sheets has a scroll bar, which the one sheet of the stub does not.
		var room := list.label_room() - list.get_theme_stylebox(&"scroll", &"VScrollBar").get_minimum_size().x
		var fewest := 1000
		for title: String in ["Plan 12.300000 to 12.860000", "Profile 12.300000 to 12.860000", "Sections 12.300000 to 13.100000"]:
			var label := SheetList.sheet_label({"number": 24, "title": title})
			var lead := label.length() - title.length()
			var shown := 0
			for count in range(1, title.length() + 1):
				var cut := label.left(lead + count) + ("" if count == title.length() else "…")
				if font.get_string_size(cut, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x <= room:
					shown = count
			fewest = mini(fewest, shown)
		print("T-284 sheet list %s at 1280 px: list %.0f wide, %.0f px for a label, %d characters of a name" % [preset,
			editor.page().side_panel().size.x, room, fewest])
		assert_int(fewest).append_failure_message(String(preset)).is_greater_equal(24)
	editor.page().list_width_chosen.emit(260.0)
	assert_float(shell.settings().sheet_list_width()).is_equal(260.0)

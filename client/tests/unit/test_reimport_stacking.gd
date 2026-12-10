extends GdUnitTestSuite
## The stacked re-import windows of T-156 B1, fix round 4: Esc passes the keyboard to the window still open when the one in front closes,
## in both orders; the Hidden objects window is sized from its laid-out rows; a re-import leaves no file behind for the next Import; and the
## docked chrome names the status bar and the visible data popover.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
## The Hidden objects window's height for N one-line rows, after two frames (fix round 4): the reviewer's measurement.
const _HIDDEN_HEIGHTS := {1: 160, 2: 160, 3: 185, 5: 263, 8: 380, 25: 396}


func _two_frames() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _two_frames()
	return shell


## A real key press of Escape, through the input queue, as the keyboard sends it.
func _press_escape() -> void:
	var event := InputEventKey.new()
	event.keycode = KEY_ESCAPE
	event.physical_keycode = KEY_ESCAPE
	event.pressed = true
	Input.parse_input_event(event)
	await _two_frames()


func _report_dict() -> Dictionary:
	return {
		"added": [{"key": "b-new", "id": "g-1", "subclass": "building", "anchor": [1.0, 2.0, -3.0]}],
		"changed": [], "removed": [],
		"added_count": 1, "changed_count": 0, "removed_count": 0, "unchanged_count": 2,
		"orphaned_count": 0, "orphaned_overrides": [], "truncated": false,
	}


func _hidden_overrides(count: int) -> Array[Dictionary]:
	var overrides: Array[Dictionary] = []
	for index in count:
		overrides.append({"object_id": "b-%02d" % index, "hidden": true, "height_m": null, "note": "Note %d" % index})
	return overrides


## The report over an open Import dialog: Esc in the report hands the keyboard to Import, and Esc in Import closes it.
func test_escape_in_the_report_over_import_passes_the_keyboard_to_import() -> void:
	var shell := await _make_shell()
	shell._import_dialog.popup_centered()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._change_report.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._change_report.visible).is_false()
	assert_bool(shell._import_dialog.visible).is_true()
	assert_bool(shell._import_dialog.has_focus()).is_true()
	await _press_escape()
	assert_bool(shell._import_dialog.visible).is_false()


## Import in front of the report: Esc in Import hands the keyboard to the report, and Esc in the report closes it.
func test_escape_in_import_over_the_report_passes_the_keyboard_to_the_report() -> void:
	var shell := await _make_shell()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._import_dialog.popup_centered()
	await _two_frames()
	shell._import_dialog.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._import_dialog.visible).is_false()
	assert_bool(shell._change_report.visible).is_true()
	assert_bool(shell._change_report.has_focus()).is_true()
	await _press_escape()
	assert_bool(shell._change_report.visible).is_false()


## The Hidden objects window over the report, and the report over the Hidden objects window, in both orders.
func test_escape_passes_the_keyboard_between_the_report_and_the_hidden_objects_window_in_both_orders() -> void:
	var shell := await _make_shell()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._hidden_dialog.show_for("Harbour blocks", _hidden_overrides(2))
	await _two_frames()
	shell._hidden_dialog.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._hidden_dialog.visible).is_false()
	assert_bool(shell._change_report.has_focus()).is_true()
	await _press_escape()
	assert_bool(shell._change_report.visible).is_false()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._hidden_dialog.show_for("Harbour blocks", _hidden_overrides(2))
	await _two_frames()
	shell._change_report.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._change_report.visible).is_false()
	assert_bool(shell._hidden_dialog.has_focus()).is_true()
	await _press_escape()
	assert_bool(shell._hidden_dialog.visible).is_false()


## The height window over the report: Esc in it hands the keyboard to the report.
func test_escape_in_the_height_window_over_the_report_passes_the_keyboard_to_the_report() -> void:
	var shell := await _make_shell()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._height_dialog.show_for("b-1", 12.0, "")
	await _two_frames()
	shell._height_dialog.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._height_dialog.visible).is_false()
	assert_bool(shell._change_report.has_focus()).is_true()


## The report, Hidden objects and the height window open together: Esc in the height window hands the keyboard to Hidden objects, and the next Esc to the report.
func test_escape_in_the_height_window_over_hidden_objects_over_the_report_passes_the_keyboard_to_hidden_objects_then_the_report() -> void:
	var shell := await _make_shell()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._hidden_dialog.show_for("Harbour blocks", _hidden_overrides(2))
	await _two_frames()
	shell._height_dialog.show_for("b-1", 12.0, "")
	await _two_frames()
	shell._height_dialog.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._height_dialog.visible).is_false()
	assert_bool(shell._hidden_dialog.visible).is_true()
	assert_bool(shell._hidden_dialog.has_focus()).is_true()
	await _press_escape()
	assert_bool(shell._hidden_dialog.visible).is_false()
	assert_bool(shell._change_report.visible).is_true()
	assert_bool(shell._change_report.has_focus()).is_true()


## The height window open behind Hidden objects over the report: Esc in Hidden objects hands the keyboard to the height window, not to the report.
func test_escape_in_hidden_objects_over_the_height_window_passes_the_keyboard_to_the_height_window_not_the_report() -> void:
	var shell := await _make_shell()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	shell._height_dialog.show_for("b-1", 12.0, "")
	await _two_frames()
	shell._hidden_dialog.show_for("Harbour blocks", _hidden_overrides(2))
	await _two_frames()
	shell._hidden_dialog.grab_focus()
	await _two_frames()
	await _press_escape()
	assert_bool(shell._hidden_dialog.visible).is_false()
	assert_bool(shell._height_dialog.visible).is_true()
	assert_bool(shell._height_dialog.has_focus()).is_true()
	await _press_escape()
	assert_bool(shell._height_dialog.visible).is_false()
	assert_bool(shell._change_report.has_focus()).is_true()


## The docked chrome names the status bar and the visible data popover; a hidden popover is not in it (fix round 4, A13 and A14).
func test_the_docked_chrome_names_the_status_bar_and_the_visible_data_popover() -> void:
	var shell := await _make_shell()
	var status := shell._status_bar.get_global_rect()
	assert_bool(_contains(shell.docked_chrome_rects(), status)).is_true()
	shell._data_popover.show()
	await _two_frames()
	var popover := Rect2(Vector2(shell._data_popover.position), Vector2(shell._data_popover.size))
	assert_bool(_contains(shell.docked_chrome_rects(), popover)).is_true()
	shell._data_popover.hide()
	await _two_frames()
	assert_bool(_contains(shell.docked_chrome_rects(), popover)).is_false()


func _contains(rects: Array[Rect2], wanted: Rect2) -> bool:
	for rect: Rect2 in rects:
		if rect.is_equal_approx(wanted):
			return true
	return false


## The Hidden objects window is sized from its laid-out rows after two frames, and its height is the reviewer's measurement for each count.
func test_the_hidden_objects_window_is_sized_to_its_rows_after_two_frames() -> void:
	get_window().size = Vector2i(1600, 900)
	for count: int in _HIDDEN_HEIGHTS:
		var dialog := HiddenObjectsDialog.new()
		add_child(dialog)
		auto_free(dialog)
		dialog.show_for("Harbour blocks", _hidden_overrides(count))
		await _two_frames()
		assert_int(dialog.size.y).is_equal(_HIDDEN_HEIGHTS[count])
		# Centred for the size it has now, not for the first size it opened at (fix round 4).
		assert_int(dialog.position.y).is_equal(roundi(float(900 - dialog.size.y) / 2.0))
		dialog.hide()
		await _two_frames()


## A Show again that refreshes a shown window sizes it to the new rows as well.
func test_a_refresh_of_a_shown_hidden_objects_window_sizes_it_to_the_new_rows() -> void:
	get_window().size = Vector2i(1600, 900)
	var dialog := HiddenObjectsDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.show_for("Harbour blocks", _hidden_overrides(25))
	await _two_frames()
	dialog.show_for("Harbour blocks", _hidden_overrides(1))
	await _two_frames()
	assert_int(dialog.size.y).is_equal(160)


## A window the user has moved after it opened keeps its place when it is sized again.
func test_the_hidden_objects_window_keeps_a_place_the_user_has_moved_it_to() -> void:
	get_window().size = Vector2i(1600, 900)
	var dialog := HiddenObjectsDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.show_for("Harbour blocks", _hidden_overrides(1))
	dialog.position = Vector2i(40, 60)
	await _two_frames()
	assert_int(dialog.position.x).is_equal(40)
	assert_int(dialog.position.y).is_equal(60)


## A re-import ends with its files and lock cleared: the next normal Import starts empty and does not offer the re-import's file.
func test_a_normal_import_after_a_re_import_starts_empty_and_offers_no_re_import_file() -> void:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog._reimport_locked = true
	dialog._reimport_of = "source-1"
	dialog._reimport_name = "Harbour blocks"
	dialog._files = PackedStringArray(["blocks.geojson"])
	dialog._unlock_reimport()
	assert_bool(dialog._reimport_locked).is_false()
	assert_str(dialog._reimport_of).is_empty()
	assert_bool(dialog._files.is_empty()).is_true()


## The files entered before a normal import are kept between normal imports: only a re-import's lock clears them.
func test_a_plain_import_keeps_its_files_when_no_re_import_was_locked() -> void:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog._files = PackedStringArray(["blocks.geojson"])
	dialog._unlock_reimport()
	assert_bool(dialog._files.size() == 1).is_true()

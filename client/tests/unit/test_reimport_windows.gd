extends GdUnitTestSuite
## The re-import windows of T-156 B1, fix round 1: the change report and the Hidden objects window are AcceptDialogs (Close, not exclusive,
## Esc closes them) that draw on each preset's dialog panel, with text at 4.5:1 or better computed from the resolved theme colours; F
## pressed in the report reaches the camera manager; the report opens at the right edge of the view; Enter confirms the height dialog; the
## shell's fly-to waits 10 s for a building and marks a removed one for 5 s, counted on an injectable clock.

const _ENGINEERING := &"engineering"
const _SANDBOX := &"sandbox"
const _MIN_RATIO := 4.5
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _report: ChangeReportDialog
var _hidden: HiddenObjectsDialog
var _height: ObjectHeightDialog
var _followed: Array = []
var _confirmed: Array = []


## A camera manager that records what the shell hands it instead of moving the camera.
class SpyCamera extends CameraManager:
	var forwarded: Array = []
	var flown: Array = []

	func forward_input(event: InputEvent) -> void:
		forwarded.append(event)

	func fly_to(point: PackedFloat64Array, _offset_px: Vector2 = Vector2.ZERO) -> void:
		flown.append(point)


## A context field that records the selection and pin requests instead of loading tiles.
class SpyField extends ContextField:
	var waits: Array = []
	var pins: Array = []

	func request_select(object_id: String, timeout_s: float) -> void:
		waits.append([object_id, timeout_s])

	func show_pin(anchor: PackedFloat64Array, seconds: float) -> void:
		pins.append([anchor, seconds])


func before_test() -> void:
	_followed = []
	_confirmed = []
	_report = ChangeReportDialog.new()
	add_child(_report)
	auto_free(_report)
	_report.follow_requested.connect(_record_follow)
	_hidden = HiddenObjectsDialog.new()
	add_child(_hidden)
	auto_free(_hidden)
	_height = ObjectHeightDialog.new()
	add_child(_height)
	auto_free(_height)
	_height.height_confirmed.connect(_record_confirmed)


func after_test() -> void:
	Session.set_context_request_override(Callable())


func _record_follow(event: InputEvent) -> void:
	_followed.append(event)


func _record_confirmed(object_id: String, height_m: float, note: String) -> void:
	_confirmed.append([object_id, height_m, note])


func _report_dict() -> Dictionary:
	return {
		"added": [{"key": "b-new", "id": "g-1", "subclass": "building", "anchor": [1.0, 2.0, -3.0]}],
		"changed": [], "removed": [],
		"added_count": 1, "changed_count": 0, "removed_count": 0, "unchanged_count": 2,
		"orphaned_count": 0, "orphaned_overrides": [], "truncated": false,
	}


## The colour of `foreground` drawn over an opaque `backdrop`: a translucent panel over black is the worst case the scene can show behind it.
static func _composite(foreground: Color, backdrop: Color) -> Color:
	var alpha := foreground.a
	return Color(
		foreground.r * alpha + backdrop.r * (1.0 - alpha),
		foreground.g * alpha + backdrop.g * (1.0 - alpha),
		foreground.b * alpha + backdrop.b * (1.0 - alpha),
		1.0,
	)


## WCAG 2.x contrast ratio of two opaque colours.
static func _contrast(a: Color, b: Color) -> float:
	var light_a := _luminance(a)
	var light_b := _luminance(b)
	return (maxf(light_a, light_b) + 0.05) / (minf(light_a, light_b) + 0.05)


static func _luminance(colour: Color) -> float:
	return 0.2126 * _linear(colour.r) + 0.7152 * _linear(colour.g) + 0.0722 * _linear(colour.b)


static func _linear(channel: float) -> float:
	if channel <= 0.03928:
		return channel / 12.92
	return pow((channel + 0.055) / 1.055, 2.4)


func _in_preset(preset_id: StringName) -> void:
	var theme := UiPreset.builtin(preset_id).theme
	_report.theme = theme
	_hidden.theme = theme
	_height.theme = theme


# --- the windows are AcceptDialogs, Close, not exclusive ----------------------------------------------------------------------------

func test_both_windows_are_accept_dialogs_with_close_and_no_exclusivity() -> void:
	assert_bool(_report is AcceptDialog).is_true()
	assert_bool(_hidden is AcceptDialog).is_true()
	assert_str(_report.get_ok_button().text).is_equal("Close")
	assert_str(_hidden.get_ok_button().text).is_equal("Close")
	assert_bool(_report.exclusive).is_false()
	assert_bool(_hidden.exclusive).is_false()
	assert_bool(_report.dialog_close_on_escape).is_true()
	assert_bool(_hidden.dialog_close_on_escape).is_true()


## Esc is Godot's AcceptDialog behaviour, switched on by dialog_close_on_escape (the headless runner does not deliver synthetic keys to an
## unfocused window, so the property is what the test can check; the windowed capture shows the windows open and closable).
func test_escape_is_on_for_both_windows() -> void:
	assert_bool(_report.dialog_close_on_escape).is_true()
	assert_bool(_hidden.dialog_close_on_escape).is_true()


# --- F in the report reaches the camera path (D2) ------------------------------------------------------------------------------

func test_f_pressed_in_the_visible_report_is_forwarded_as_the_follow_event() -> void:
	_report.visible = true
	var key := InputEventKey.new()
	key.keycode = KEY_F
	key.physical_keycode = KEY_F
	key.pressed = true
	_report._unhandled_key_input(key)
	assert_int(_followed.size()).is_equal(1)
	assert_object(_followed[0]).is_same(key)


func test_f_is_not_forwarded_while_the_report_is_hidden() -> void:
	var key := InputEventKey.new()
	key.keycode = KEY_F
	key.physical_keycode = KEY_F
	key.pressed = true
	_report._unhandled_key_input(key)
	assert_int(_followed.size()).is_equal(0)


func test_the_shell_passes_the_report_follow_event_to_the_camera_manager() -> void:
	var shell := await _make_shell()
	var camera := SpyCamera.new()
	auto_free(camera)
	shell.set("_camera_manager", camera)
	var report := shell.get("_change_report") as ChangeReportDialog
	var key := InputEventKey.new()
	key.keycode = KEY_F
	key.physical_keycode = KEY_F
	key.pressed = true
	report.follow_requested.emit(key)
	assert_int(camera.forwarded.size()).is_equal(1)
	assert_object(camera.forwarded[0]).is_same(key)


# --- placement at the right edge of the view (D7) ------------------------------------------------------------------------------

## The placement rule, as a pure function (the windowed capture checks the live window): 420 px wide, 16 px in from the view's right and top,
## its height the content's but at least 160 and at most 60 % of the view.
func test_the_report_opens_at_the_right_edge_of_the_view_420_wide_inset_16() -> void:
	var rect := ChangeReportDialog.placement_for(Rect2(100.0, 50.0, 1000.0, 800.0), 300.0)
	assert_vector(Vector2(rect.size)).is_equal(Vector2(420.0, 300.0))
	# The frame's top is 16 px below the view's top: the position is the content's, under the 36 px title bar.
	assert_vector(Vector2(rect.position)).is_equal(Vector2(100.0 + 1000.0 - 420.0 - 16.0, 50.0 + 16.0 + 36.0))
	# The view's centre is at x 600: the report stays to its right, clear of a fly-to's object.
	assert_bool(rect.position.x > 600).is_true()


func test_the_report_height_is_its_content_up_to_60_percent_of_the_view() -> void:
	var view := Rect2(100.0, 50.0, 1000.0, 800.0)
	assert_int(ChangeReportDialog.placement_for(view, 900.0).size.y).is_equal(480)
	assert_int(ChangeReportDialog.placement_for(view, 100.0).size.y).is_equal(160)
	assert_int(ChangeReportDialog.placement_for(Rect2(0.0, 0.0, 1000.0, 300.0), 900.0).size.y).is_equal(180)


## A re-import's report: Added 0, Changed 2 993 with 40 rows listed (cut), Removed 1. It opens on the short Added tab.
func _cut_changed_report() -> Dictionary:
	var changed: Array = []
	for index in 40:
		changed.append({"key": "b-changed-%02d" % index, "id": "g-changed-%02d" % index, "subclass": "building", "anchor": [1.0, 2.0, -3.0]})
	return {
		"added": [], "changed": changed,
		"removed": [{"key": "b-old", "id": "g-removed-0001", "subclass": "building", "anchor": [7.0, 8.0, -9.0]}],
		"added_count": 0, "changed_count": 2993, "removed_count": 1, "unchanged_count": 2140,
		"orphaned_count": 0, "orphaned_overrides": [], "truncated": true,
	}


## Switching through the tabs of a report that opens on a short tab keeps the window's size, Close inside the window and clear of the list
## at every tab, and draws the truncation line on the cut tab only (T-156 B1, fix round 7). Both presets, two window sizes.
func test_every_tab_of_a_report_fits_one_window_with_close_clear_of_its_list_in_both_presets_and_sizes() -> void:
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		for view_size: Vector2 in [Vector2(1600.0, 900.0), Vector2(1280.0, 720.0)]:
			_in_preset(preset_id)
			_report.set_view(Rect2(Vector2.ZERO, view_size))
			_report.show_report("Harbour blocks", _cut_changed_report(), [] as Array[Dictionary], true)
			var tabs := _report.find_child("Tabs", true, false) as TabContainer
			await _two_frames()
			var window := _report.size
			var close := _report.get_ok_button()
			var column := _report.find_child("Column", true, false) as Control
			var column_min := column.get_combined_minimum_size().y
			var row := _report.find_child("TruncationRow", true, false) as Control
			var notice := _report.find_child("Truncated", true, false) as Label
			for tab in 3:
				tabs.current_tab = tab
				await _two_frames()
				var where := "%s %s, tab %d" % [preset_id, view_size, tab]
				assert_bool(_report.size == window).append_failure_message("%s: the window changed size to %s" % [where, _report.size]).is_true()
				# The content asks for the same height on every tab: the notice's line is reserved, blank where the tab is whole.
				assert_float(column.get_combined_minimum_size().y).append_failure_message("%s: the content asks for another height" % where).is_equal(column_min)
				var list_bottom := _report.list_of(tab).get_global_rect().end.y
				var close_top := close.get_global_rect().position.y
				assert_bool(list_bottom <= close_top).append_failure_message("%s: the list ends at %s, under Close at %s" % [where, list_bottom, close_top]).is_true()
				assert_bool(close.get_global_rect().end.y <= float(_report.size.y)).append_failure_message("%s: Close is outside the window" % where).is_true()
				assert_bool(_report.truncated_shown()).append_failure_message("%s: the truncation line is drawn wrongly" % where).is_equal(tab == 1)
				# The notice's row sits above Close on every tab; on the cut tab the notice lies inside the row, and the row is at least as tall
				# as the notice's minimum height (fix round 8).
				var row_rect := row.get_global_rect()
				assert_bool(row_rect.end.y <= close_top).append_failure_message("%s: the notice row ends at %s, under Close at %s" % [where, row_rect.end.y, close_top]).is_true()
				if tab == 1:
					assert_bool(row_rect.encloses(notice.get_global_rect())).append_failure_message("%s: the notice lies outside its row" % where).is_true()
					assert_bool(row_rect.size.y >= notice.get_combined_minimum_size().y).append_failure_message("%s: the row is shorter than the notice" % where).is_true()


# --- the preset panel and 4.5:1 text (D1), both presets ------------------------------------------------------------------------

func test_the_report_draws_on_the_preset_panel_with_4_5_to_1_text_in_both_presets() -> void:
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		var panel := UiPreset.builtin(preset_id).theme.get_stylebox("panel", "AcceptDialog") as StyleBoxFlat
		assert_object(_report.get_theme_stylebox("panel", "AcceptDialog")).is_same(panel)
		var backdrop := _composite(panel.bg_color, Color.BLACK)
		_report.show_report("Harbour blocks", _report_dict(), [], true)
		var summary := _report.find_child("Summary", true, false) as Label
		var summary_ratio := _contrast(_composite(summary.get_theme_color("font_color"), backdrop), backdrop)
		assert_float(summary_ratio).is_greater_equal(_MIN_RATIO)
		var list := _report.list_of(0)
		var list_panel := list.get_theme_stylebox("panel") as StyleBoxFlat
		var list_ratio := _contrast(list.get_theme_color("font_color"), list_panel.bg_color)
		assert_float(list_ratio).is_greater_equal(_MIN_RATIO)
		var selected := list.get_theme_stylebox("selected") as StyleBoxFlat
		var selected_ratio := _contrast(
			list.get_theme_color("font_selected_color"), _composite(selected.bg_color, list_panel.bg_color)
		)
		assert_float(selected_ratio).is_greater_equal(_MIN_RATIO)
		var tabs := _report.find_child("Tabs", true, false) as TabContainer
		var tab_panel := _composite(panel.bg_color, Color.BLACK)
		var selected_tab := tabs.get_theme_stylebox("tab_selected") as StyleBoxFlat
		var unselected_tab := tabs.get_theme_stylebox("tab_unselected") as StyleBoxFlat
		var selected_tab_ratio := _contrast(
			tabs.get_theme_color("font_selected_color"), _composite(selected_tab.bg_color, tab_panel)
		)
		var unselected_tab_ratio := _contrast(
			tabs.get_theme_color("font_unselected_color"), _composite(unselected_tab.bg_color, tab_panel)
		)
		assert_float(selected_tab_ratio).is_greater_equal(_MIN_RATIO)
		assert_float(unselected_tab_ratio).is_greater_equal(_MIN_RATIO)


func test_the_hidden_objects_window_draws_on_the_preset_panel_with_4_5_to_1_text_in_both_presets() -> void:
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		var panel := UiPreset.builtin(preset_id).theme.get_stylebox("panel", "AcceptDialog") as StyleBoxFlat
		assert_object(_hidden.get_theme_stylebox("panel", "AcceptDialog")).is_same(panel)
		var backdrop := _composite(panel.bg_color, Color.BLACK)
		_hidden.show_for("Harbour blocks", [])
		var empty := _hidden.find_child("Empty", true, false) as Label
		assert_float(_contrast(_composite(empty.get_theme_color("font_color"), backdrop), backdrop)).is_greater_equal(_MIN_RATIO)


## Every text and band pair of a report list meets 4.5:1 in both presets: normal, hovered, selected, hovered and selected, and selected with
## focus. A band is composited over the panel, as the window draws it (T-156 B1, fix round 6): a double-clicked row must stay legible under
## the pointer, and the Engineering preset once drew it white on white.
func test_every_row_state_of_the_report_list_meets_4_5_to_1_in_both_presets() -> void:
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		_report.show_report("Harbour blocks", _report_dict(), [], true)
		var list := _report.list_of(0)
		var panel := list.get_theme_stylebox("panel") as StyleBoxFlat
		var panel_colour := _composite(panel.bg_color, Color.BLACK)
		# Every row state is defined by the preset's own theme, not left to the engine's defaults (fix round 6).
		var preset_theme := UiPreset.builtin(preset_id).theme
		for style_name: String in ["hovered", "hovered_selected", "hovered_selected_focus"]:
			assert_bool(preset_theme.has_stylebox(style_name, "ItemList")).append_failure_message("%s: %s is not in the theme" % [preset_id, style_name]).is_true()
		assert_bool(preset_theme.has_color("font_hovered_selected_color", "ItemList")).append_failure_message("%s: font_hovered_selected_color is not in the theme" % preset_id).is_true()
		# The hovered-and-selected bands are the preset's selected bands, not the engine's defaults (fix round 6).
		assert_object(list.get_theme_stylebox("hovered_selected")).append_failure_message("%s: hovered and selected band" % preset_id).is_same(list.get_theme_stylebox("selected"))
		assert_object(list.get_theme_stylebox("hovered_selected_focus")).append_failure_message("%s: hovered, selected and focused band" % preset_id).is_same(list.get_theme_stylebox("selected_focus"))
		var states := {
			"normal": ["font_color", "", panel_colour],
			"hovered": ["font_hovered_color", "hovered", panel_colour],
			"selected": ["font_selected_color", "selected", panel_colour],
			"hovered and selected": ["font_hovered_selected_color", "hovered_selected", panel_colour],
			"selected with focus": ["font_selected_color", "selected_focus", panel_colour],
			"hovered and selected with focus": ["font_hovered_selected_color", "hovered_selected_focus", panel_colour],
		}
		for state: String in states:
			var entry: Array = states[state]
			var text_colour := list.get_theme_color(entry[0] as StringName)
			var band_colour: Color = entry[2]
			if not String(entry[1]).is_empty():
				var band := list.get_theme_stylebox(entry[1] as StringName) as StyleBoxFlat
				assert_object(band).append_failure_message("%s: %s has no flat band" % [preset_id, state]).is_not_null()
				if band == null:
					continue
				band_colour = _composite(band.bg_color, panel_colour)
			var ratio := _contrast(_composite(text_colour, band_colour), band_colour)
			assert_float(ratio).append_failure_message("%s: %s is %.2f:1" % [preset_id, state, ratio]).is_greater_equal(_MIN_RATIO)


# --- the height dialog: Enter confirms, the error keeps the window narrow enough for OK (D2, D5) -------------------------------

func test_enter_in_the_height_field_reports_the_problem_and_enter_in_the_note_confirms() -> void:
	_height.show_for("b-1", 12.0, "")
	_height.height_field().text = "tall"
	_height.height_field().text_submitted.emit("tall")
	assert_str(_height.error_text()).is_not_empty()
	assert_array(_confirmed).is_empty()
	_height.height_field().text = "14.5"
	_height.note_field().text = "surveyed"
	_height.note_field().text_submitted.emit("surveyed")
	assert_array(_confirmed).is_equal([["b-1", 14.5, "surveyed"]])


func test_the_error_line_has_a_minimum_width_so_the_window_cannot_grow_past_the_screen() -> void:
	var error := _height.find_child("Error", true, false) as Label
	assert_float(error.custom_minimum_size.x).is_greater_equal(ObjectHeightDialog.ERROR_MIN_WIDTH_PX)


# --- object pin and the fly-to timings on an injectable clock (D8) ------------------------------------------------------------

func test_the_pending_selection_gives_up_after_10_seconds_counted_on_the_injected_clock() -> void:
	var field := ContextField.new()
	auto_free(field)
	var notes: Array = []
	var record := func(text: String) -> void: notes.append(text)
	EventBus.status_message.connect(record)
	field.request_select("g-missing", 10.0)
	field.advance(9.9)
	assert_array(notes).is_empty()
	field.advance(0.2)
	assert_array(notes).is_equal(["The object is not in a loaded tile, so it cannot be selected yet."])
	EventBus.status_message.disconnect(record)


func test_a_removed_objects_pin_is_freed_after_5_seconds_counted_on_the_injected_clock() -> void:
	var pin := ObjectPin.new(PackedFloat64Array([1.0, 2.0, -3.0]), 5.0)
	auto_free(pin)
	pin.advance(4.9)
	assert_bool(pin.is_queued_for_deletion()).is_false()
	pin.advance(0.2)
	assert_bool(pin.is_queued_for_deletion()).is_true()


func test_the_pin_keeps_at_least_6_px_on_screen_at_the_held_distance() -> void:
	var far := 400.0
	var view_h := 900.0
	var fov := 50.0
	var radius := ObjectPin.radius_for_min_width(far, fov, view_h)
	var width_px := radius * 2.0 * view_h / (2.0 * far * tan(deg_to_rad(fov) * 0.5))
	assert_float(width_px).is_greater_equal(6.0 - 0.0001)
	assert_float(ObjectPin.radius_for_min_width(10.0, fov, view_h)).is_equal(ObjectPin.RADIUS_M)


func test_the_shell_gives_a_building_10_s_and_a_removed_object_a_5_s_pin() -> void:
	var shell := await _make_shell()
	var camera := SpyCamera.new()
	auto_free(camera)
	var field := SpyField.new()
	auto_free(field)
	shell.set("_camera_manager", camera)
	shell.set("_context_field", field)
	shell._on_fly_to_requested({"id": "g-1", "anchor": PackedFloat64Array([1.0, 0.0, -1.0]), "mode": "added", "key": "b-new"})
	shell._on_fly_to_requested({"id": "g-2", "anchor": PackedFloat64Array([2.0, 0.0, -2.0]), "mode": "removed", "key": "b-old"})
	assert_array(field.waits).is_equal([["g-1", 10.0]])
	assert_int(field.pins.size()).is_equal(1)
	assert_float(float(field.pins[0][1])).is_equal(5.0)
	assert_int(camera.flown.size()).is_equal(2)


## A removed row's fly-to clears the selection the earlier fly-to made, its tint and any selection still waiting for its tile, and keeps
## the pin, so the Inspector shows no card while the pin marks where the object was (T-156 B1, fix round 6).
func test_a_removed_fly_to_clears_the_selection_its_tint_and_its_wait_and_keeps_the_pin() -> void:
	var shell := await _make_shell()
	var camera := SpyCamera.new()
	auto_free(camera)
	var field := ContextField.new()
	auto_free(field)
	shell.set("_camera_manager", camera)
	shell.set("_context_field", field)
	Session.select_context_object({"id": "g-1", "kind": "buildings", "source_name": "Harbour blocks", "source_id": "s-1"})
	field.set_highlight(Vector3i.ZERO, "g-1")
	field.request_select("g-2", 10.0)
	assert_str(Session.selection().id()).is_equal("g-1")
	shell._on_fly_to_requested({"id": "g-3", "anchor": PackedFloat64Array([2.0, 0.0, -2.0]), "mode": "removed", "key": "b-old"})
	assert_bool(Session.selection().kind() == SelectionState.KIND_NONE).is_true()
	assert_str(Session.selection().id()).is_empty()
	assert_bool(Session.context_object().is_empty()).is_true()
	assert_bool(field.get("_highlighted")).is_false()
	assert_bool((field.get("_select_wait") as Dictionary).is_empty()).is_true()
	var pins := field.get_children().filter(func(node: Node) -> bool: return node is ObjectPin)
	assert_int(pins.size()).is_equal(1)


# --- the selection tint follows the object's id (D3) -------------------------------------------------------------------------

func test_the_tint_follows_the_object_id_into_a_rebuilt_tile_and_tints_nothing_when_it_is_gone() -> void:
	var field := ContextField.new()
	auto_free(field)
	field.set_highlight(Vector3i(1, 0, 2), "b-2")
	var tile := ContextTile.new()
	auto_free(tile)
	tile.objects.assign([{"id": "b-1"}, {"id": "b-2"}, {"id": "b-3"}])
	assert_int(int(field.call("_index_of_highlight", tile))).is_equal(1)
	# The tile is rebuilt with its objects in another order: the same object now has another index.
	var rebuilt := ContextTile.new()
	auto_free(rebuilt)
	rebuilt.objects.assign([{"id": "b-2"}, {"id": "b-1"}, {"id": "b-3"}])
	assert_int(int(field.call("_index_of_highlight", rebuilt))).is_equal(0)
	# The object is hidden, so the rebuilt tile no longer holds it: nothing is tinted.
	var without := ContextTile.new()
	auto_free(without)
	without.objects.assign([{"id": "b-1"}, {"id": "b-3"}])
	assert_int(int(field.call("_index_of_highlight", without))).is_equal(-1)


# --- first open: the content's minimum is the real one, the list scrolls, Close stays clear (fix round 2) ---------------------

func _big_report(count: int) -> Dictionary:
	var added: Array = []
	for index in count:
		added.append({"key": "building-%03d" % index, "id": "g-%03d" % index, "subclass": "house", "anchor": [1.0, 2.0, 3.0]})
	return {
		"added": added, "changed": [], "removed": [],
		"added_count": count, "changed_count": 0, "removed_count": 0, "unchanged_count": 14,
		"orphaned_count": 1, "orphaned_overrides": ["o1"], "truncated": false,
	}


## The orphaned block gives up lines down to two before the content cap rises, and never goes below two lines (fix round 4, A3 and A5).
## The loop covers every view height from 300 to 720: a height where the cap rises must already have the block at its two-line floor.
func test_the_orphaned_block_shrinks_to_two_lines_before_the_content_cap_rises() -> void:
	get_window().size = Vector2i(1600, 900)
	var overrides: Array[Dictionary] = []
	var ids: Array = []
	for index in 12:
		overrides.append({"object_id": "o%d" % index, "hidden": true, "height_m": null, "note": "a long note number %d that wraps onto a second line in the window" % index})
		ids.append("o%d" % index)
	var report := {"added": [], "changed": [], "removed": [], "added_count": 0, "changed_count": 0, "removed_count": 0, "unchanged_count": 2, "orphaned_count": 12, "orphaned_overrides": ids, "truncated": false}
	_report.show_report("Harbour", report, overrides, true)
	var shrunk := 0
	for height in range(300, 721, 10):
		_report.set_view(Rect2(0.0, 0.0, 1600.0, float(height)))
		var content := _report._fit_content()
		var orphan := _report._orphan_scroll.custom_minimum_size.y
		var two_lines := minf(_report._orphan_height, 2.0 * _report._line_height())
		if orphan < _report._orphan_height - 0.5:
			shrunk += 1
		assert_float(orphan).is_greater_equal(two_lines - 0.5)
		if content > float(height) * ChangeReportDialog.HEIGHT_SHARE:
			assert_float(orphan).is_less_equal(two_lines + 0.5)
	assert_int(shrunk).is_greater(0)


## A list's panel is not a line wider than the orphaned block beside its scroll bar: each orphaned label keeps the text width less the bar (fix
## round 4, A9 and A11). The minimum width is the one the layout uses, and the size is set at once, before any frame.
func test_an_orphaned_line_keeps_the_text_width_less_its_scroll_bar_at_once_and_after_layout() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
	var overrides: Array[Dictionary] = []
	var ids: Array = []
	for index in 12:
		overrides.append({"object_id": "o%d" % index, "hidden": true, "height_m": null, "note": "a long note number %d that wraps onto a second line in the window" % index})
		ids.append("o%d" % index)
	var report := {"added": [], "changed": [], "removed": [], "added_count": 0, "changed_count": 0, "removed_count": 0, "unchanged_count": 2, "orphaned_count": 12, "orphaned_overrides": ids, "truncated": false}
	_report.show_report("Harbour", report, overrides, true)
	var expected := _report._text_width() - _report._orphan_bar_width()
	var labels := _report._orphaned.find_children("Orphan", "Label", true, false)
	assert_int(labels.size()).is_greater(0)
	for label: Label in labels:
		assert_float(label.custom_minimum_size.x).is_equal(expected)
		assert_float(label.size.x).is_equal(expected)
	await _two_frames()
	var scroll := _report.find_child("OrphanScroll", true, false) as ScrollContainer
	for label: Label in labels:
		assert_float(label.size.x).is_less_equal(scroll.size.x - scroll.get_v_scroll_bar().get_combined_minimum_size().x + 0.5)


## A list's floor is its 60 px minimum plus its panel padding, so one item does not make a sliver (fix round 4, A30).
func test_a_single_item_list_asks_for_the_60_px_floor_plus_its_panel_padding() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(0.0, 0.0, 1600.0, 900.0))
	_report.show_report("Harbour", _big_report(1), [] as Array[Dictionary], true)
	assert_float(_report.list_of(0).custom_minimum_size.y).is_equal(68.0)


## Three to ten items show every row inside the list, with no scroll bar (fix round 4).
func test_three_to_ten_items_show_every_row_without_a_scroll_bar() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(0.0, 0.0, 1600.0, 900.0))
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		for count in range(3, 11):
			_report.show_report("Harbour", _big_report(count), [] as Array[Dictionary], true)
			await _two_frames()
			# A list scrolls when its content is taller than its page: the scroll range is the difference, and it must be none.
			var bar := _report.list_of(0).get_v_scroll_bar()
			assert_float(bar.max_value).is_less_equal(bar.page + 0.5)


func _two_frames() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func test_the_first_open_of_a_small_and_of_a_long_report_fits_its_minimum_and_keeps_close_clear() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
	var overrides: Array[Dictionary] = [{"object_id": "o1", "hidden": true, "height_m": null, "note": "to demolish"}]
	for count: int in [1, 80]:
		_report.show_report("Harbour", _big_report(count), overrides, true)
		await _two_frames()
		var margin := _report.find_child("Margin", true, false) as Control
		assert_float(margin.size.y).is_less_equal(margin.get_combined_minimum_size().y + 4.0)
		assert_bool(_report.get_ok_button().get_rect().end.y <= _report.size.y).is_true()
		_report.hide()


func test_the_hidden_objects_window_fits_its_minimum_with_a_realistic_set_and_keeps_close_clear() -> void:
	get_window().size = Vector2i(1600, 900)
	var overrides: Array[Dictionary] = [
		{"object_id": "b-1", "hidden": true, "height_m": null, "note": "to demolish"},
		{"object_id": "b-2", "hidden": true, "height_m": 15.0, "note": ""},
		{"object_id": "b-3", "hidden": true, "height_m": null, "note": "kept from the survey"},
	]
	_hidden.show_for("Harbour blocks", overrides)
	await _two_frames()
	var margin := _hidden.find_child("Margin", true, false) as Control
	assert_float(margin.size.y).is_less_equal(margin.get_combined_minimum_size().y + 4.0)
	assert_bool(_hidden.get_ok_button().get_rect().end.y <= _hidden.size.y).is_true()


func test_an_80_item_list_scrolls_inside_the_window() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
	_report.show_report("Harbour", _big_report(80), [] as Array[Dictionary], true)
	await _two_frames()
	var list := _report.list_of(0)
	assert_int(list.item_count).is_equal(80)
	assert_bool(list.get_v_scroll_bar().visible).is_true()
	assert_bool(list.get_global_rect().end.y <= _report.size.y).is_true()
	assert_bool(_report.get_ok_button().get_rect().end.y <= _report.size.y).is_true()


func test_the_report_opens_with_the_focus_on_its_list_not_on_close() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
	_report.show_report("Harbour", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	assert_bool(_report.gui_get_focus_owner() == _report.list_of(0)).is_true()


func test_the_report_is_placed_at_its_rectangle_and_not_centred() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(0.0, 0.0, 1600.0, 900.0))
	_report.show_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	assert_int(_report.position.x).is_equal(1600 - 420 - 16)


## The list focus and cursor are visible: a 2 px border at 3:1 or better against the list panel, in both presets (fix round 2).
func test_the_list_focus_and_cursor_draw_at_3_to_1_or_better_in_both_presets() -> void:
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		var list := _report.list_of(0)
		var list_panel := list.get_theme_stylebox("panel") as StyleBoxFlat
		var panel_colour := _composite(list_panel.bg_color, Color.BLACK)
		for style_name: StringName in [&"focus", &"cursor"]:
			var style := list.get_theme_stylebox(style_name) as StyleBoxFlat
			assert_int(style.border_width_left).is_greater_equal(2)
			assert_float(_contrast(_composite(style.border_color, panel_colour), panel_colour)).is_greater_equal(3.0)


## The tint of a rebuilt tile follows the object's id, whatever index it had in the tile before (fix round 2, F6).
func test_a_rebuilt_tile_is_tinted_by_its_objects_id_not_by_the_index_it_had_before() -> void:
	var field := ContextField.new()
	add_child(field)
	auto_free(field)
	var key := ContextField.key_of("buildings", 0, 0)
	field._install(_tinted_job(key, ["b-1", "b-2", "b-3"]))
	field.set_highlight(key, "b-2")
	assert_int(field.tile_at(key).selected_object()).is_equal(1)
	field._install(_tinted_job(key, ["b-2", "b-1", "b-3"]))
	assert_int(field.tile_at(key).selected_object()).is_equal(0)
	# A third rebuild puts it last: a tint fixed at index 0 would be wrong here.
	field._install(_tinted_job(key, ["b-1", "b-3", "b-2"]))
	assert_int(field.tile_at(key).selected_object()).is_equal(2)


static func _tinted_job(key: Vector3i, ids: Array) -> Dictionary:
	var objects: Array = []
	for id: String in ids:
		objects.append({"id": id, "kind": "buildings"})
	var surface := {
		"name": "walls", "material": "building_wall",
		"positions": PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)]),
		"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
		"indices": PackedInt32Array([0, 1, 2]),
		"object_of_vertex": PackedFloat32Array([0.0, 0.0, 0.0]),
		"aabb": AABB(Vector3.ZERO, Vector3(1.0, 0.0, 1.0)),
	}
	return {
		"key": key, "revision": 1, "digest": "d", "anchor": PackedFloat64Array([0.0, 0.0, 0.0]), "objects": objects,
		"built": [surface], "instances": [], "thinned": false,
	}


## The shell places the report in the free area of each preset: clear of the ribbon, the panels, the status bar and the timeline, and
## inside the 3D view (fix round 2). Sandbox's view is full-bleed under the floating panels, so the view alone is not enough.
func test_the_report_docks_in_the_free_area_clear_of_the_chrome_in_both_presets() -> void:
	for preset_id: StringName in [&"engineering", &"sandbox"]:
		var shell := await _make_shell()
		shell.apply_preset(preset_id)
		await _two_frames()
		shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
		await _two_frames()
		var report := shell.get("_change_report") as ChangeReportDialog
		var frame := Rect2(Vector2(report.position) - Vector2(1.0, 36.0), Vector2(report.size) + Vector2(2.0, 37.0))
		for rect: Rect2 in shell.chrome_rects():
			if rect.is_equal_approx(frame):
				continue
			assert_bool(frame.intersects(rect)).is_false()
		var view := shell.view_rect()
		assert_bool(frame.position.x >= view.position.x and frame.end.x <= view.end.x).is_true()


## The shell hands the report its 3D view, so it opens at that view's right edge (fix round 2, F13).
func test_the_shell_opens_the_report_at_the_right_edge_of_its_3d_view() -> void:
	var shell := await _make_shell()
	shell.apply_preset(&"engineering")
	await _two_frames()
	shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	var report := shell.get("_change_report") as ChangeReportDialog
	var view := shell.view_rect()
	assert_int(report.position.x).is_equal(roundi(view.end.x) - 420 - 16)


## A bar held far from the camera is drawn at least 6 px wide, so the scale reaches the drawn mesh (fix round 2, F16).
func test_a_pin_held_far_from_the_camera_has_its_bar_scaled_to_6_px() -> void:
	var camera := Camera3D.new()
	add_child(camera)
	auto_free(camera)
	camera.global_position = Vector3(0.0, 0.0, 400.0)
	var pin := ObjectPin.new(PackedFloat64Array([0.0, 0.0, 0.0]), 5.0)
	add_child(pin)
	auto_free(pin)
	pin.advance(0.0, camera)
	var mesh := pin.get("_mesh") as CylinderMesh
	var view_h := camera.get_viewport().get_visible_rect().size.y
	assert_float(mesh.top_radius).is_equal_approx(ObjectPin.radius_for_min_width(400.0, camera.fov, view_h), 0.0001)
	assert_bool(mesh.top_radius > ObjectPin.RADIUS_M).is_true()


## An exponent beyond a double's range is refused before the text is parsed: "1e999".to_float() logs a runtime error (fix round 3, G6).
func test_an_exponent_beyond_a_double_is_detected_before_parsing() -> void:
	assert_bool(ObjectHeightDialog._exponent_beyond_double("1e999")).is_true()
	assert_bool(ObjectHeightDialog._exponent_beyond_double("-1e999")).is_true()
	assert_bool(ObjectHeightDialog._exponent_beyond_double("1e-999")).is_true()
	assert_bool(ObjectHeightDialog._exponent_beyond_double("1e308")).is_false()
	assert_bool(ObjectHeightDialog._exponent_beyond_double("14.5")).is_false()


## A non-finite height is refused as not a number, before the range check (fix round 2).
func test_a_height_that_is_not_finite_is_refused_as_not_a_number() -> void:
	for text: String in ["1e999", "-1e999", "nan", "inf"]:
		assert_str(ObjectHeightDialog.height_error(text)).is_equal("Enter the height in metres, as a number.")


## The note placeholder fits its field at the dialog's width (fix round 2).
func test_the_note_placeholder_fits_the_note_field() -> void:
	_height.show_for("b-1", 12.0, "")
	await _two_frames()
	var field := _height.note_field()
	var font := field.get_theme_font("font")
	var font_size := field.get_theme_font_size("font_size")
	var text_width := font.get_string_size("Why you changed it", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var padding := field.get_theme_stylebox("normal").get_minimum_size().x
	assert_float(text_width).is_less_equal(field.size.x - padding)


# --- fix round 3: obstacles are docked chrome, the minimum holds, the content fits the window's width -------------------------

## A window beside a bar it can shorten above keeps its minimum: a bar too low to leave the minimum above it is overlapped instead (G20).
func test_a_shortening_stops_at_the_minimum_and_a_window_that_cannot_fit_overlaps_the_chrome() -> void:
	var view := Rect2(0.0, 0.0, 1600.0, 900.0)
	# The window's frame is 576 tall here; a bar at y 300 leaves 268 px above it, so the window shortens to 232 px of content.
	var above: Array[Rect2] = [Rect2(1000.0, 300.0, 600.0, 100.0)]
	assert_int(ChangeReportDialog.placement_for(view, 900.0, above).size.y).is_equal(232)
	# A bar whose top leaves less than MIN_SIZE.y plus the title bar above it cannot be fit beside: the window keeps its 540 px height.
	var tall: Array[Rect2] = [Rect2(1000.0, 200.0, 600.0, 300.0)]
	assert_int(ChangeReportDialog.placement_for(view, 900.0, tall).size.y).is_equal(540)


## Whatever chrome lies in the way, the window's content is never shorter than MIN_SIZE.y (T-156 B1, fix round 3): the reviewer's probe
## frames, a ribbon, a status bar and a stack of them.
func test_no_chrome_arrangement_gives_the_content_less_than_its_minimum_height() -> void:
	var view := Rect2(280.0, 92.0, 1000.0, 634.0)
	var arrangements: Array[Array] = [
		[Rect2(409.0, 234.0, 782.0, 397.0)],
		[Rect2(0.0, 0.0, 1600.0, 92.0), Rect2(1100.0, 300.0, 300.0, 200.0)],
		[Rect2(1000.0, 200.0, 600.0, 300.0), Rect2(1000.0, 560.0, 600.0, 60.0)],
		[Rect2(1180.0, 110.0, 400.0, 180.0), Rect2(1180.0, 300.0, 400.0, 260.0), Rect2(280.0, 700.0, 1000.0, 26.0)],
	]
	for obstacles: Array in arrangements:
		for content: float in [40.0, 300.0, 900.0]:
			var typed: Array[Rect2] = []
			typed.assign(obstacles)
			var rect := ChangeReportDialog.placement_for(view, content, typed)
			assert_int(rect.size.y).is_greater_equal(ChangeReportDialog.MIN_SIZE.y)


## The shell opens the report on the Result step, with the Import dialog still open, at 1600x900 and 1280x720 in both presets: the report
## keeps its minimum height and the Import dialog stays where it is (T-156 B1, fix round 3).
## The report may overlap an open Import dialog: it keeps its minimum height, and the Import dialog keeps its place (fix round 4 renamed it).
func test_the_report_opens_over_an_open_import_dialog_and_may_overlap_it_at_its_minimum_height_in_both_windows_and_presets() -> void:
	for window_size: Vector2 in [Vector2(1600.0, 900.0), Vector2(1280.0, 720.0)]:
		for preset_id: StringName in [&"engineering", &"sandbox"]:
			var shell := await _make_shell(window_size)
			shell.apply_preset(preset_id)
			await _two_frames()
			var import := shell.get("_import_dialog") as Window
			import.popup_centered(Vector2i(780, 520))
			await _two_frames()
			var import_before := import.position
			shell._show_change_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
			await _two_frames()
			var report := shell.get("_change_report") as ChangeReportDialog
			assert_int(report.size.y).is_greater_equal(ChangeReportDialog.MIN_SIZE.y)
			assert_bool(import.visible).is_true()
			assert_vector(Vector2(import.position)).is_equal(Vector2(import_before))
			shell.get_parent().queue_free()
			await _two_frames()


## Each list asks for one row per item, from 60 px up to its 240 px cap (G12).
func test_a_list_asks_for_one_row_per_item_between_its_minimum_and_its_cap() -> void:
	get_window().size = Vector2i(1600, 900)
	# A view tall enough for both lists: a shorter one would shrink them to fit its cap (see the first-open test).
	_report.set_view(Rect2(0.0, 0.0, 1600.0, 900.0))
	_report.show_report("Harbour", _big_report(8), [] as Array[Dictionary], true)
	# The bounds are literal: a test that read the constants would pass with a mutated constant (fix round 3, G12).
	# 8 rows of 24 px and the list panel's 8 px of vertical padding (fix round 4).
	assert_float(_report.list_of(0).custom_minimum_size.y).is_equal(200.0)
	_report.show_report("Harbour", _big_report(30), [] as Array[Dictionary], true)
	assert_float(_report.list_of(0).custom_minimum_size.y).is_equal(248.0)


## The orphaned block is capped at 96 px, and its lines overflow it inside a scroll bar (G7).
func test_the_orphaned_block_is_capped_and_scrolls_inside_the_window() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
	var overrides: Array[Dictionary] = []
	var ids: Array = []
	for index in 12:
		overrides.append({"object_id": "o%d" % index, "hidden": true, "height_m": null, "note": "a long note number %d that wraps onto a second line in the window" % index})
		ids.append("o%d" % index)
	var report := {"added": [], "changed": [], "removed": [], "added_count": 0, "changed_count": 0, "removed_count": 0, "unchanged_count": 2, "orphaned_count": 12, "orphaned_overrides": ids, "truncated": false}
	_report.show_report("Harbour", report, overrides, true)
	await _two_frames()
	var scroll := _report.find_child("OrphanScroll", true, false) as ScrollContainer
	assert_float(scroll.custom_minimum_size.y).is_less_equal(96.0)
	assert_bool(scroll.get_v_scroll_bar().visible).is_true()


## The Hidden objects rows are capped at 320 px and scroll, their scroll bar and every Show again button inside the window (G8b, width).
func test_the_hidden_rows_scroll_in_a_capped_box_and_stay_inside_the_window_in_both_presets() -> void:
	get_window().size = Vector2i(1600, 900)
	var many: Array[Dictionary] = []
	for index in 25:
		many.append({"object_id": "b-%02d" % index, "hidden": true, "height_m": null if index % 2 == 0 else 14.0, "note": "kept from the survey, number %d, with a longer note that has to wrap" % index})
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		_hidden.show_for("Harbour blocks", many)
		await _two_frames()
		var scroll := _hidden.find_child("RowsScroll", true, false) as ScrollContainer
		assert_float(scroll.custom_minimum_size.y).is_less_equal(320.0)
		assert_bool(scroll.get_v_scroll_bar().visible).is_true()
		assert_float(scroll.get_v_scroll_bar().get_global_rect().end.x).is_less_equal(float(_hidden.size.x))
		assert_float(scroll.get_global_rect().end.x).is_less_equal(float(_hidden.size.x))
		var rows := _hidden.find_child("Rows", true, false) as VBoxContainer
		for row: Node in rows.get_children():
			var button := (row as HBoxContainer).get_child(1) as Control
			assert_float(button.get_global_rect().end.x).is_less_equal(float(_hidden.size.x))
		_hidden.hide()


## The report's content and each scroll bar lie inside the window, the 80-item list and the orphaned block included, in both presets (width).
func test_the_content_and_its_scroll_bars_lie_inside_the_report_in_both_presets() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
	var overrides: Array[Dictionary] = []
	var ids: Array = []
	for index in 12:
		overrides.append({"object_id": "o%d" % index, "hidden": true, "height_m": null, "note": "a long note number %d that wraps onto a second line" % index})
		ids.append("o%d" % index)
	var report := {"added": _big_report(80)["added"], "changed": [], "removed": [], "added_count": 80, "changed_count": 0, "removed_count": 0, "unchanged_count": 14, "orphaned_count": 12, "orphaned_overrides": ids, "truncated": true}
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		_report.show_report("Harbour", report, overrides, true)
		await _two_frames()
		var width := float(_report.size.x)
		var margin := _report.find_child("Margin", true, false) as Control
		assert_float(margin.get_global_rect().end.x).is_less_equal(width)
		var list := _report.list_of(0)
		assert_bool(list.get_v_scroll_bar().visible).is_true()
		assert_float(list.get_global_rect().end.x).is_less_equal(width)
		assert_float(list.get_v_scroll_bar().get_global_rect().end.x).is_less_equal(width)
		var scroll := _report.find_child("OrphanScroll", true, false) as ScrollContainer
		assert_bool(scroll.get_v_scroll_bar().visible).is_true()
		assert_float(scroll.get_global_rect().end.x).is_less_equal(width)
		assert_float(scroll.get_v_scroll_bar().get_global_rect().end.x).is_less_equal(width)
		_report.hide()


## The summary and the orphaned lines take the width the theme leaves (the panel's content margins on both sides, then the content's own
## margins), and each Hidden objects row's text takes what its scroll bar and button leave (G2, G16, G17).
func test_the_text_minimum_widths_come_from_the_theme_in_both_presets() -> void:
	get_window().size = Vector2i(1600, 900)
	for preset_id: StringName in [_ENGINEERING, _SANDBOX]:
		_in_preset(preset_id)
		var panel := UiPreset.builtin(preset_id).theme.get_stylebox("panel", "AcceptDialog")
		var text_width := float(ChangeReportDialog.WIDTH_PX) - panel.get_content_margin(SIDE_LEFT) - panel.get_content_margin(SIDE_RIGHT) - 24.0
		_report.set_view(Rect2(280.0, 92.0, 1000.0, 634.0))
		_report.show_report("Harbour", _report_dict(), [] as Array[Dictionary], true)
		var summary := _report.find_child("Summary", true, false) as Label
		assert_float(summary.custom_minimum_size.x).is_equal(text_width)
		_report.hide()
		_hidden.show_for("Harbour blocks", [{"object_id": "b-1", "hidden": true, "height_m": null, "note": "kept from the survey"}] as Array[Dictionary])
		await _two_frames()
		var row := _hidden.find_child("Rows", true, false).get_child(0) as HBoxContainer
		var button := row.get_child(1) as Button
		var scroll := _hidden.find_child("RowsScroll", true, false) as ScrollContainer
		var expected := text_width - scroll.get_v_scroll_bar().get_combined_minimum_size().x - button.get_combined_minimum_size().x - float(row.get_theme_constant("separation"))
		assert_float((row.get_child(0) as Label).custom_minimum_size.x).is_equal_approx(expected, 0.01)
		_hidden.hide()


## The window's own frame is not an obstacle when the report is opened again while it shows (G21): its place does not change.
func test_reopening_the_report_while_it_shows_keeps_its_place() -> void:
	get_window().size = Vector2i(1600, 900)
	_report.set_view(Rect2(0.0, 0.0, 1600.0, 900.0))
	_report.show_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	var first := _report.position
	var own := Rect2(Vector2(_report.position) - Vector2(1.0, 36.0), Vector2(_report.size) + Vector2(2.0, 37.0))
	var obstacles: Array[Rect2] = [own]
	_report.set_view(Rect2(0.0, 0.0, 1600.0, 900.0), obstacles)
	_report.show_report("Harbour blocks", _report_dict(), [] as Array[Dictionary], true)
	await _two_frames()
	assert_vector(Vector2(_report.position)).is_equal(Vector2(first))


# --- helpers -------------------------------------------------------------------------------------------------------------------

func _make_shell(size: Vector2 = Vector2(1600.0, 900.0)) -> UiShell:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	shell.set_anchors_preset(Control.PRESET_FULL_RECT)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell

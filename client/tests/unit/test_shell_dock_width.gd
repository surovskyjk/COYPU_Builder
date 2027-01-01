extends GdUnitTestSuite
## The docks of the shell keep their columns at 1280 × 720 (T-199 items 3 and 4). A dock whose row is wider than its column never grows past
## the window (Sandbox) or into the 3D view (Engineering): the Inspector's right edge stays on the window, and the Library placed under
## the Layers shares the Layers' width and stops at the column's edge. Since T-268 (F376) the Inspector does not scroll sideways: its
## body is laid out at the card's width, and its rows give way.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _SIZE := Vector2i(1280, 720)
const _WIDE_ROW_PX := 420.0
const _ENGINEERING := &"engineering"
const _SANDBOX := &"sandbox"

var _shell: UiShell


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame
	get_window().size = Vector2i(64, 64)


func _shell_in(preset_id: StringName) -> UiShell:
	get_window().size = _SIZE
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(_SIZE)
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


## A row of a dock body that is `_WIDE_ROW_PX` wide at least, as the Inspector's widest choice row can be.
func _wide_row(dock: DockPanel) -> Control:
	var row := Label.new()
	row.name = "WideRow"
	row.text = "A row that cannot wrap, as wide as a choice and its caption together"
	row.custom_minimum_size = Vector2(_WIDE_ROW_PX, 20.0)
	dock.body().add_child(row)
	return row


## At 1280 × 720 in Sandbox, the Inspector's card stays inside the window although one of its rows is wider than the card: the card keeps
## its width, and never reaches past the window's right edge (T-199 item 3). It shows no sideways scroll bar (T-268): the body takes the
## card's width (a row that cannot shrink, as this one, is cut at the card's edge; the Inspector's own rows shrink, test_inspector_fits).
func test_in_sandbox_at_1280_a_wide_inspector_row_does_not_push_the_card_past_the_window() -> void:
	await _shell_in(_SANDBOX)
	var inspector := _shell.panel(UiShell.PANEL_INSPECTOR)
	_wide_row(inspector)
	await get_tree().process_frame
	await get_tree().process_frame
	var window := Rect2(Vector2.ZERO, Vector2(_SIZE))
	assert_float(inspector.get_global_rect().end.x).append_failure_message("the Inspector runs to %.1f, past the window's %d px" %
		[inspector.get_global_rect().end.x, _SIZE.x]).is_less_equal(window.end.x)
	assert_float(inspector.get_combined_minimum_size().x).append_failure_message("the Inspector asks for %.1f px in a %.1f px card" %
		[inspector.get_combined_minimum_size().x, inspector.size.x]).is_less_equal(inspector.size.x)
	assert_bool(inspector.is_width_bound()).append_failure_message("the Inspector's body is not bound by its width").is_true()
	assert_bool(inspector.scroll().horizontal_scroll_mode == ScrollContainer.SCROLL_MODE_DISABLED).append_failure_message(
		"the Inspector scrolls sideways").is_true()
	assert_bool(inspector.scroll().get_h_scroll_bar().visible).append_failure_message("the Inspector shows a sideways scroll bar").is_false()


## At 1280 × 720 in Engineering, a dock placed under the Layers in the left column (the Library) keeps the column's width, stops at the
## column's edge and never draws into the 3D view (T-199 item 4). The column clips what it holds, so the wide row cannot leave it.
func test_in_engineering_at_1280_a_dock_under_the_layers_stays_in_the_left_column() -> void:
	await _shell_in(_ENGINEERING)
	var layers := _shell.panel(UiShell.PANEL_LAYERS)
	var column := layers.get_parent() as Control
	assert_bool(column.clip_contents).append_failure_message("the left column does not clip what it holds").is_true()
	var library := DockPanel.create(&"library", "Library", "")
	column.add_child(library)
	auto_free(library)
	layers.anchor_top = 0.0
	layers.anchor_bottom = 0.45
	layers.offset_top = 0.0
	layers.offset_bottom = 0.0
	library.anchor_left = 0.0
	library.anchor_right = 1.0
	library.anchor_top = 0.45
	library.anchor_bottom = 1.0
	library.offset_left = 0.0
	library.offset_right = 0.0
	library.offset_top = 0.0
	library.offset_bottom = 0.0
	_wide_row(library)
	await get_tree().process_frame
	await get_tree().process_frame
	await get_tree().process_frame
	# The Layers list ends above the terrain opacity slider's row: the list scrolls in its own space, never under the slider (T-199 item 4).
	var tree := layers.find_child("Tree", true, false) as Control
	var opacity := layers.find_child("TerrainOpacityRow", true, false) as Control
	assert_object(tree).is_not_null()
	assert_object(opacity).is_not_null()
	assert_float(tree.get_global_rect().end.y).append_failure_message("the Layers list ends at %.1f, under the opacity row at %.1f" %
		[tree.get_global_rect().end.y, opacity.get_global_rect().position.y]).is_less_equal(opacity.get_global_rect().position.y + 0.5)
	var view := _shell.view_rect()
	var column_rect := column.get_global_rect()
	assert_float(library.get_global_rect().size.x).append_failure_message("the Library is %.1f px wide, the Layers %.1f px" %
		[library.get_global_rect().size.x, layers.get_global_rect().size.x]).is_equal_approx(layers.get_global_rect().size.x, 0.5)
	assert_float(library.get_global_rect().end.x).append_failure_message("the Library draws to %.1f, into the 3D view from %.1f" %
		[library.get_global_rect().end.x, view.position.x]).is_less_equal(view.position.x)
	assert_float(library.get_global_rect().end.x).append_failure_message("the Library leaves its column").is_less_equal(column_rect.end.x)


## T-357: when the body needs more height its rows are laid out once more, after the sort that may be running.
func test_a_body_that_needs_more_height_is_laid_out_again() -> void:
	var dock := auto_free(DockPanel.create(&"rows", "Rows", "")) as DockPanel
	add_child(dock)
	dock.size = Vector2(320.0, 600.0)
	dock.bound_width()
	var upper := Control.new()
	upper.custom_minimum_size.y = 90.0
	var lower := Label.new()
	dock.body().add_child(upper)
	dock.body().add_child(lower)
	for _frame in 3:
		await get_tree().process_frame
	lower.position.y = 20.0
	dock.body().minimum_size_changed.emit()
	for _frame in 3:
		await get_tree().process_frame
	assert_float(lower.position.y).is_greater_equal(90.0)

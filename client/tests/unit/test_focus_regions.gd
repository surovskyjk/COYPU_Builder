extends GdUnitTestSuite
## The focus regions (T-162): the F6 order and its wrap, the region of the focus owner, Tab that never leaves a region, the control a
## region remembers, a panel that registers and one that is freed, and the controls a region's Tab order takes. No backend is involved:
## the regions are plain controls under a host node in the tree.

var _host: Control
var _view: Button
var _layers_root: VBoxContainer
var _layers_a: Button
var _layers_b: Button
var _inspector_root: VBoxContainer
var _inspector_field: Button
var _bottom_root: VBoxContainer
var _bottom_hidden: Button
var _bottom_visible: Button
var _regions: FocusRegions
var _changes: Array[StringName] = []


func before_test() -> void:
	_host = Control.new()
	_host.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(_host)
	auto_free(_host)
	_view = _button("View")
	_layers_root = _panel("Layers")
	_layers_a = _button("Layer A", _layers_root)
	_layers_b = _button("Layer B", _layers_root)
	_inspector_root = _panel("Inspector")
	_inspector_field = _button("Field", _inspector_root)
	_bottom_root = _panel("Bottom")
	_bottom_hidden = _button("Hidden", _bottom_root)
	_bottom_hidden.visible = false
	_bottom_visible = _button("Visible", _bottom_root)
	var label := Label.new()
	label.text = "Not focusable"
	_layers_root.add_child(label)
	_regions = FocusRegions.new(_host)
	_regions.register(&"view", _view, 0)
	_regions.register(&"layers", _layers_root, 1)
	_regions.register(&"inspector", _inspector_root, 2)
	_regions.register(&"bottom", _bottom_root, 3)
	_regions.region_changed.connect(_on_region_changed)
	_changes.clear()


func _button(text: String, parent: Node = null) -> Button:
	var button := Button.new()
	button.text = text
	button.focus_mode = Control.FOCUS_ALL
	(parent if parent != null else _host).add_child(button)
	return button


func _panel(name_text: String) -> VBoxContainer:
	var panel := VBoxContainer.new()
	panel.name = name_text
	_host.add_child(panel)
	return panel


func _on_region_changed(region: StringName) -> void:
	_changes.append(region)


func _names() -> Array:
	return Array(_regions.names())


func test_regions_are_listed_in_the_order_they_were_given() -> void:
	assert_array(_names()).is_equal([&"view", &"layers", &"inspector", &"bottom"])


func test_f6_moves_forward_through_the_regions_and_wraps_to_the_view() -> void:
	assert_bool(_regions.focus(&"view")).is_true()
	assert_bool(_regions.next()).is_true()
	assert_str(String(_regions.current())).is_equal("layers")
	_regions.next()
	assert_str(String(_regions.current())).is_equal("inspector")
	_regions.next()
	assert_str(String(_regions.current())).is_equal("bottom")
	_regions.next()
	assert_str(String(_regions.current())).is_equal("view")


func test_shift_f6_moves_backward_and_wraps_to_the_bottom() -> void:
	_regions.focus(&"view")
	_regions.previous()
	assert_str(String(_regions.current())).is_equal("bottom")
	_regions.previous()
	assert_str(String(_regions.current())).is_equal("inspector")


func test_current_is_empty_when_the_focus_owner_is_in_no_region() -> void:
	_host.get_viewport().gui_release_focus()
	assert_str(String(_regions.current())).is_empty()


func test_next_from_no_focus_goes_to_the_region_last_focused() -> void:
	_regions.focus(&"inspector")
	_host.get_viewport().gui_release_focus()
	_regions.next()
	assert_str(String(_regions.current())).is_equal("bottom")


func test_focus_returns_to_the_control_last_focused_in_the_region() -> void:
	_regions.focus(&"layers")
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)
	_layers_b.grab_focus()
	_regions.focus(&"view")
	_regions.focus(&"layers")
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_b)


## T-162 (a live walkthrough found it): a control remembered in a region and freed since is dropped, not assigned to a typed variable.
func test_a_remembered_control_that_was_freed_falls_back_to_the_first_control_of_the_region() -> void:
	_layers_b.grab_focus()
	_regions.focus(&"view")
	_layers_b.free()
	assert_bool(_regions.focus(&"layers")).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)


## T-162 (a live walkthrough found it): a focused control freed by a panel's refresh leaves no owner, and its region is still the last one,
## so the focus can go back to the region it was in.
func test_a_focused_control_freed_by_a_refresh_keeps_its_region_as_the_last_one() -> void:
	_regions.focus(&"layers")
	_layers_b.grab_focus()
	_layers_b.free()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_null()
	assert_str(String(_regions.last())).is_equal("layers")
	assert_bool(_regions.focus(_regions.last())).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)


## T-162 (a live walkthrough found it): a disabled button refuses the focus, so Tab skips it and never leaves the region through it.
func test_a_disabled_button_is_not_in_the_tab_order() -> void:
	var disabled := _button("Disabled", _layers_root)
	disabled.disabled = true
	assert_bool(_regions.focusables(&"layers").has(disabled)).is_false()
	_layers_b.grab_focus()
	_regions.cycle(true)
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)


func test_a_menu_button_is_not_in_the_tab_order_without_a_screen_reader() -> void:
	var menu := MenuButton.new()
	menu.text = "Menu"
	_layers_root.add_child(menu)
	assert_int(menu.focus_mode).is_equal(Control.FOCUS_ACCESSIBILITY)
	assert_array(_regions.focusables(&"layers")).contains_exactly([_layers_a, _layers_b])


func test_focus_takes_the_first_focusable_control_of_a_region_when_none_was_focused() -> void:
	assert_bool(_regions.focus(&"bottom")).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_bottom_visible)


func test_tab_wraps_inside_the_focused_region_and_never_leaves_it() -> void:
	_layers_b.grab_focus()
	assert_bool(_regions.cycle(true)).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)
	assert_bool(_regions.cycle(true)).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_b)
	_regions.cycle(false)
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)
	assert_str(String(_regions.current())).is_equal("layers")


func test_tab_skips_hidden_controls_and_controls_that_take_no_focus() -> void:
	var controls := _regions.focusables(&"bottom")
	assert_array(controls).is_equal([_bottom_visible])


func test_region_changed_reports_each_region_the_focus_enters() -> void:
	_regions.focus(&"view")
	_regions.focus(&"layers")
	assert_array(_changes).is_equal([&"view", &"layers"])
	# A release emits no gui_focus_changed, so nothing is reported for it: the shell puts the focus back in the same frame.
	_host.get_viewport().gui_release_focus()
	assert_array(_changes).is_equal([&"view", &"layers"])
	assert_str(String(_regions.current())).is_empty()


## T-162 (F6 dead end): a region with no focusable control is skipped in both directions, so F6 never stops on it.
func test_f6_skips_a_region_with_no_focusable_control_in_both_directions() -> void:
	_bottom_visible.visible = false
	assert_array(_regions.focusables(&"bottom")).is_empty()
	_regions.focus(&"inspector")
	assert_bool(_regions.next()).is_true()
	assert_str(String(_regions.current())).is_equal("view")
	assert_bool(_regions.previous()).is_true()
	assert_str(String(_regions.current())).is_equal("inspector")
	assert_bool(_regions.previous()).is_true()
	assert_str(String(_regions.current())).is_equal("layers")


## T-162 (F6 dead end): when no region can take the focus, F6 reports that nothing moved, so the key is not taken.
func test_next_and_previous_report_false_when_no_region_can_take_the_focus() -> void:
	for control: Control in [_view, _layers_a, _layers_b, _inspector_field, _bottom_visible]:
		control.visible = false
	assert_bool(_regions.next()).is_false()
	assert_bool(_regions.previous()).is_false()


## T-162: the control a region remembers is chosen only while it is still in the region's Tab order: hidden or disabled, it is not.
func test_a_remembered_control_that_is_hidden_or_disabled_is_not_the_landing_control() -> void:
	_layers_b.grab_focus()
	_regions.focus(&"view")
	_layers_b.visible = false
	assert_bool(_regions.focus(&"layers")).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_a)
	_layers_a.grab_focus()
	_regions.focus(&"view")
	_layers_a.disabled = true
	_layers_b.visible = true
	_layers_b.disabled = false
	assert_bool(_regions.focus(&"layers")).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_layers_b)


## T-162: a control added to a region after it was registered is in the region's Tab order and is reached by Tab.
func test_a_control_added_after_registration_joins_the_region_and_is_reached_by_tab() -> void:
	var late := _button("Late", _inspector_root)
	assert_array(_regions.focusables(&"inspector")).contains([late])
	_inspector_field.grab_focus()
	assert_bool(_regions.cycle(true)).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(late)
	assert_bool(_regions.cycle(true)).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(_inspector_field)


## T-162: a TabContainer's internal tab bar is in its region's Tab order, first, so the bar is reachable by Tab and F6.
func test_the_internal_tab_bar_of_a_tab_container_is_in_its_region() -> void:
	_bottom_visible.visible = false
	var tabs := TabContainer.new()
	tabs.focus_mode = Control.FOCUS_NONE
	_bottom_root.add_child(tabs)
	var page := Control.new()
	page.name = "Page"
	tabs.add_child(page)
	var bar := tabs.get_tab_bar()
	bar.focus_mode = Control.FOCUS_ALL
	assert_array(_regions.focusables(&"bottom")).is_equal([bar])
	assert_bool(_regions.focus(&"bottom")).is_true()
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(bar)


func test_a_region_registered_at_an_order_joins_the_f6_cycle_there_and_leaves_when_freed() -> void:
	var panel := _panel("Test")
	var control := _button("Test control", panel)
	_regions.register(&"test", panel, -1)
	assert_array(_names()).is_equal([&"test", &"view", &"layers", &"inspector", &"bottom"])
	_regions.focus(&"bottom")
	_regions.next()
	assert_str(String(_regions.current())).is_equal("test")
	assert_object(_host.get_viewport().gui_get_focus_owner()).is_same(control)
	_regions.next()
	assert_str(String(_regions.current())).is_equal("view")
	panel.free()
	assert_array(_names()).is_equal([&"view", &"layers", &"inspector", &"bottom"])
	_regions.focus(&"bottom")
	_regions.next()
	assert_str(String(_regions.current())).is_equal("view")


func test_a_region_whose_root_is_freed_is_skipped_by_f6() -> void:
	_inspector_root.free()
	assert_array(_names()).is_equal([&"view", &"layers", &"bottom"])
	_regions.focus(&"layers")
	_regions.next()
	assert_str(String(_regions.current())).is_equal("bottom")


func test_a_control_inside_a_region_counts_as_in_that_region() -> void:
	_inspector_field.grab_focus()
	assert_str(String(_regions.current())).is_equal("inspector")
	assert_object(_regions.root(&"inspector")).is_same(_inspector_root)
	assert_object(_regions.root(&"missing")).is_null()

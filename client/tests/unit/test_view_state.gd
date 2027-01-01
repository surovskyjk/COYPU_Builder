extends GdUnitTestSuite
## The view state (T-144 A): [ViewState] itself and its forwarding through [Session] and [EventBus]; the ribbon's Mode menu, driven with
## real input; the 3D viewport's draw mode and anti-aliasing, applied by [code]main.gd[/code]'s static helpers; the wireframe switch,
## which runs in the scene's [method Node._enter_tree]; and the Rendering rows of Settings, clicked with real input. The root window's
## own draw mode is never changed.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _MAIN := preload("res://scene/main.gd")
const _SETTINGS_PATH := "user://t144a_view_%d_%d.cfg"

var _window_size := Vector2i.ZERO
var _shell: UiShell = null
var _paths: Array[String] = []


func before_test() -> void:
	_window_size = get_window().size
	_reset_view()


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	_reset_view()
	get_window().size = _window_size
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()


func _reset_view() -> void:
	Session.view().set_mode(ViewState.REALISTIC)
	Session.view().set_quantity(ViewState.CURVATURE)
	Session.view().set_scale(ViewState.RAMP)


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _temp_path() -> String:
	var path := _SETTINGS_PATH % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	return path


## A shell in a window of `size`, with `settings` used for its preferences when given.
func _make_shell(size: Vector2 = Vector2(1600.0, 900.0), settings: UserSettings = null) -> UiShell:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	_shell = shell
	if settings != null:
		shell.use_settings(settings)
	await _settle()
	return shell


## Presses and releases the left button at `at` through Input.parse_input_event, after the pointer is warped there (headless only).
## The Mode menu and the OptionButtons open their popups on the press, and the item is picked by a second click in the popup.
func _click_at(at: Vector2) -> void:
	Input.warp_mouse(at)
	await get_tree().process_frame
	await get_tree().process_frame
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await get_tree().process_frame
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.global_position = at
	Input.parse_input_event(press)
	await get_tree().process_frame
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = at
	release.global_position = at
	Input.parse_input_event(release)
	await _settle()


## The centre of item `index` of an open popup, in the viewport's coordinates. The items of these menus are equal in height and
## have no separators, so the popup's height divides evenly among them.
func _popup_item_point(popup: PopupMenu, index: int) -> Vector2:
	var height := float(popup.size.y)
	var top := float(popup.position.y)
	return Vector2(popup.position.x + popup.size.x * 0.5, top + height * (float(index) + 0.5) / float(popup.item_count))


## The centre of a control in the root viewport's coordinates: a control in an embedded window (a dialog) is placed relative to that window.
func _centre_of(control: Control) -> Vector2:
	var window := control.get_window()
	var offset := Vector2(window.position) if window != get_window() else Vector2.ZERO
	return offset + control.get_global_rect().get_center()


func _menu() -> MenuButton:
	return _shell.ribbon().button(Ribbon.CMD_VIEW_MODE) as MenuButton


## A SubViewport of the test's own, freed after the test.
func _fresh_viewport() -> SubViewport:
	var viewport := SubViewport.new()
	add_child(viewport)
	auto_free(viewport)
	return viewport


## Presses a key through Input.parse_input_event, as the keyboard would, and lets the shell see it.
func _press_key(keycode: Key, ctrl := false, shift := false) -> void:
	var key := InputEventKey.new()
	key.keycode = keycode
	key.physical_keycode = keycode
	key.pressed = true
	key.ctrl_pressed = ctrl
	key.shift_pressed = shift
	Input.parse_input_event(key)
	await _settle()


# --- ViewState ---------------------------------------------------------------------------------------------------------------------------

func test_defaults_are_realistic_curvature_and_ramp() -> void:
	var view := ViewState.new()
	assert_str(String(view.mode())).is_equal("realistic")
	assert_str(String(view.quantity())).is_equal("curvature")
	assert_str(String(view.scale())).is_equal("ramp")


func test_changed_fires_once_per_real_change() -> void:
	var view := ViewState.new()
	var count := [0]
	view.changed.connect(func() -> void: count[0] += 1)
	view.set_mode(ViewState.WIREFRAME)
	view.set_mode(ViewState.WIREFRAME)
	view.set_mode(ViewState.REALISTIC)
	view.set_quantity(ViewState.CANT)
	view.set_quantity(ViewState.CANT)
	view.set_scale(ViewState.LIMITS)
	assert_int(count[0]).is_equal(4)


func test_unknown_values_are_ignored_and_do_not_emit() -> void:
	var view := ViewState.new()
	var count := [0]
	view.changed.connect(func() -> void: count[0] += 1)
	view.set_mode(&"hologram")
	view.set_mode(&"")
	view.set_quantity(&"speed")
	view.set_scale(&"log")
	assert_str(String(view.mode())).is_equal("realistic")
	assert_str(String(view.quantity())).is_equal("curvature")
	assert_str(String(view.scale())).is_equal("ramp")
	assert_int(count[0]).is_equal(0)


func test_the_modes_a_part_has_not_built_are_accepted_by_the_state() -> void:
	var view := ViewState.new()
	view.set_mode(ViewState.XRAY)
	assert_str(String(view.mode())).is_equal("xray")
	view.set_mode(ViewState.DIAGNOSTICS)
	assert_str(String(view.mode())).is_equal("diagnostics")


func test_session_view_forwards_its_change_to_the_event_bus_once() -> void:
	var count := [0]
	var counter := func() -> void: count[0] += 1
	EventBus.view_changed.connect(counter)
	Session.view().set_mode(ViewState.WIREFRAME)
	Session.view().set_mode(ViewState.WIREFRAME)
	EventBus.view_changed.disconnect(counter)
	assert_int(count[0]).is_equal(1)
	assert_str(String(Session.view().mode())).is_equal("wireframe")


# --- The 3D viewport: draw mode and anti-aliasing -------------------------------------------------------------------------------------------

func test_the_viewport_draws_wireframe_only_in_wireframe_mode() -> void:
	var viewport := SubViewport.new()
	add_child(viewport)
	auto_free(viewport)
	var root_before := get_window().debug_draw
	var view := ViewState.new()
	view.set_mode(ViewState.WIREFRAME)
	_MAIN.apply_view_to(viewport, view)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_WIREFRAME)
	# Checked right after the wireframe apply: a later apply would otherwise overwrite a root window change.
	assert_int(get_window().debug_draw).is_equal(root_before)
	view.set_mode(ViewState.REALISTIC)
	_MAIN.apply_view_to(viewport, view)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_DISABLED)
	# A mode no part has built yet is drawn as Realistic.
	view.set_mode(ViewState.XRAY)
	_MAIN.apply_view_to(viewport, view)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_DISABLED)
	assert_int(get_window().debug_draw).is_equal(root_before)


func test_the_render_settings_set_msaa_and_taa_on_the_viewport() -> void:
	var viewport := SubViewport.new()
	add_child(viewport)
	auto_free(viewport)
	var settings := UserSettings.new()
	_MAIN.apply_render_to(viewport, settings)
	assert_int(viewport.msaa_3d).is_equal(Viewport.MSAA_4X)
	assert_bool(viewport.use_taa).is_false()
	settings.set_msaa(0)
	settings.set_taa(true)
	_MAIN.apply_render_to(viewport, settings)
	assert_int(viewport.msaa_3d).is_equal(Viewport.MSAA_DISABLED)
	assert_bool(viewport.use_taa).is_true()


## The wireframe generation is switched on by the scene's `_enter_tree`, which Godot runs before any child's `_ready`, so before the
## scene builds a mesh. The seam records the call, and nothing else calls the renderer.
func test_wireframe_generation_is_switched_on_as_the_scene_enters_the_tree() -> void:
	var calls: Array = []
	var main := (load("res://scene/main.gd") as GDScript).new() as Node
	main.set_wireframe_seam(func(on: bool) -> void: calls.append(on))
	assert_array(calls).is_empty()
	main.call("_enter_tree")
	assert_array(calls).is_equal([true])
	main.free()


# --- The Mode menu, with real input ----------------------------------------------------------------------------------------------------

## T-144 C: five mode radio items (T-190 adds Checks), a separator, the Curvature, Cant and Gradient radios, a separator, and the Ramp and Limits radios.
func test_the_mode_menu_lists_the_four_modes_then_the_diagnostics_groups() -> void:
	var shell := await _make_shell()
	var popup := _menu().get_popup()
	assert_int(popup.item_count).is_equal(19)  # the source boundaries are the last (T-347)
	assert_str(popup.get_item_text(0)).is_equal("Realistic")
	assert_str(popup.get_item_text(1)).is_equal("Wireframe")
	assert_str(popup.get_item_text(2)).is_equal("X-ray")
	assert_str(popup.get_item_text(3)).is_equal("Diagnostics")
	assert_str(popup.get_item_text(4)).is_equal("Checks")
	assert_bool(popup.is_item_separator(5)).is_true()
	assert_str(popup.get_item_text(6)).is_equal("Curvature")
	assert_str(popup.get_item_text(7)).is_equal("Cant")
	assert_str(popup.get_item_text(8)).is_equal("Gradient")
	assert_bool(popup.is_item_separator(9)).is_true()
	assert_str(popup.get_item_text(10)).is_equal("Ramp")
	assert_str(popup.get_item_text(11)).is_equal("Limits")
	assert_bool(popup.is_item_separator(12)).is_true()
	assert_str(popup.get_item_text(13)).is_equal("Engineering")
	assert_str(popup.get_item_text(14)).is_equal("Presentation")
	assert_bool(popup.is_item_separator(15)).is_true()
	assert_str(popup.get_item_text(16)).is_equal("Show editing overlays")
	assert_bool(popup.is_item_radio_checkable(0)).is_true()
	assert_bool(popup.is_item_checked(0)).is_true()
	assert_bool(popup.is_item_checked(1)).is_false()
	assert_bool(popup.is_item_checked(6)).is_true()
	assert_bool(popup.is_item_checked(10)).is_true()
	assert_object(shell.ribbon().view_mode_popup()).is_same(popup)


## Opens the Mode menu with a real click, then picks item `index` with real arrow keys and Enter (T-144 C review item 7): Down until the
## popup's focused item is `index`, then Enter. No `id_pressed` is emitted by hand.
func _pick_menu_item(index: int) -> void:
	var popup := _menu().get_popup()
	await _click_at(_menu().get_global_rect().get_center())
	var presses := 0
	while popup.get_focused_item() != index and presses < 16:
		await _tap_key(KEY_DOWN)
		presses += 1
	await _tap_key(KEY_ENTER)


## A key pressed and released through Input.parse_input_event, as the keyboard does.
func _tap_key(keycode: Key) -> void:
	for pressed in [true, false]:
		var key := InputEventKey.new()
		key.keycode = keycode
		key.physical_keycode = keycode
		key.pressed = pressed
		Input.parse_input_event(key)
		await get_tree().process_frame
	await _settle()


## The quantity and scale radios set the view and are kept for the next start (T-144 C). They are chosen with real input (review item 7).
func test_the_quantity_and_scale_radios_set_the_view_and_persist() -> void:
	var path := _temp_path()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	var popup := _menu().get_popup()
	await _pick_menu_item(7)
	assert_str(String(Session.view().quantity())).is_equal("cant")
	assert_bool(popup.is_item_checked(7)).is_true()
	assert_bool(popup.is_item_checked(6)).is_false()
	await _pick_menu_item(11)
	assert_str(String(Session.view().scale())).is_equal("limits")
	assert_bool(popup.is_item_checked(11)).is_true()
	assert_bool(popup.is_item_checked(10)).is_false()
	var saved := UserSettings.new(path)
	assert_str(String(saved.view_quantity())).is_equal("cant")
	assert_str(String(saved.view_scale())).is_equal("limits")
	assert_object(shell).is_not_null()


## A quantity or a scale chosen outside Diagnostics switches the view to Diagnostics, so the choice is seen (T-144 C review item 6). It is
## saved with the mode too, so the next start shows the same view.
func test_a_quantity_or_scale_chosen_outside_diagnostics_switches_the_view_to_diagnostics() -> void:
	var path := _temp_path()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	assert_str(String(Session.view().mode())).is_equal("realistic")
	await _pick_menu_item(8)
	assert_str(String(Session.view().mode())).is_equal("diagnostics")
	assert_str(String(Session.view().quantity())).is_equal("gradient")
	assert_bool(_menu().get_popup().is_item_checked(3)).is_true()
	assert_str(String(UserSettings.new(path).view_mode())).is_equal("diagnostics")
	_reset_view()
	await _settle()  # the button is narrower again
	await _pick_menu_item(11)
	assert_str(String(Session.view().mode())).is_equal("diagnostics")
	assert_str(String(Session.view().scale())).is_equal("limits")
	assert_object(shell).is_not_null()


func test_choosing_wireframe_with_real_clicks_sets_the_session_view() -> void:
	var shell := await _make_shell()
	var menu := _menu()
	await _click_at(menu.get_global_rect().get_center())
	assert_bool(menu.get_popup().visible).is_true()
	await _click_at(_popup_item_point(menu.get_popup(), 1))
	assert_str(String(Session.view().mode())).is_equal("wireframe")
	assert_str(menu.text).is_equal("View: Wireframe ▾")
	assert_bool(menu.get_popup().is_item_checked(1)).is_true()
	assert_bool(menu.get_popup().is_item_checked(0)).is_false()
	assert_object(shell).is_not_null()


func test_the_label_follows_the_state_and_back_again() -> void:
	var shell := await _make_shell()
	assert_str(_menu().text).is_equal("View ▾")
	Session.view().set_mode(ViewState.WIREFRAME)
	assert_str(_menu().text).is_equal("View: Wireframe ▾")
	assert_bool(_menu().get_popup().is_item_checked(1)).is_true()
	Session.view().set_mode(ViewState.REALISTIC)
	assert_str(_menu().text).is_equal("View ▾")
	assert_object(shell).is_not_null()


func test_the_mode_menu_takes_no_focus() -> void:
	var shell := await _make_shell()
	assert_int(_menu().focus_mode).is_equal(Control.FOCUS_NONE)
	assert_object(shell).is_not_null()


func test_a_choice_is_saved_and_restored_on_the_next_start() -> void:
	var path := _temp_path()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	var menu := _menu()
	await _click_at(menu.get_global_rect().get_center())
	await _click_at(_popup_item_point(menu.get_popup(), 1))
	assert_str(String(UserSettings.new(path).view_mode())).is_equal("wireframe")
	Session.view().set_mode(ViewState.REALISTIC)
	shell.close_dialogs()
	_shell = null
	var restart := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	assert_str(String(Session.view().mode())).is_equal("wireframe")
	assert_str(_menu().text).is_equal("View: Wireframe ▾")
	assert_object(restart).is_not_null()


# --- Settings: the Rendering rows ----------------------------------------------------------------------------------------------------------

func test_the_rendering_rows_show_the_saved_values() -> void:
	var path := _temp_path()
	var saved := UserSettings.new(path)
	saved.set_msaa(2)
	saved.set_taa(true)
	saved.save()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	shell.open_settings()
	await _settle()
	var dialog := shell.settings_dialog()
	assert_str(dialog.msaa_choice().get_item_text(dialog.msaa_choice().selected)).is_equal("MSAA 2×")
	assert_bool(dialog.taa_box().button_pressed).is_true()


func test_the_rendering_defaults_are_msaa_4x_and_taa_off() -> void:
	var shell := await _make_shell()
	shell.open_settings()
	await _settle()
	var dialog := shell.settings_dialog()
	assert_str(dialog.msaa_choice().get_item_text(dialog.msaa_choice().selected)).is_equal("MSAA 4×")
	assert_bool(dialog.taa_box().button_pressed).is_false()
	assert_int(dialog.msaa_choice().item_count).is_equal(4)


## Dialogs are outside the shell's focus guard, so the Rendering rows take focus as the other rows do (review item 6).
func test_the_render_rows_take_focus_like_the_other_rows() -> void:
	var shell := await _make_shell()
	shell.open_settings()
	await _settle()
	assert_int(shell.settings_dialog().msaa_choice().focus_mode).is_equal(Control.FOCUS_ALL)
	assert_int(shell.settings_dialog().taa_box().focus_mode).is_equal(Control.FOCUS_ALL)


## The Rendering rows share the grid of the style and translucency rows, so their columns line up (review item 6).
func test_the_rendering_rows_share_the_grid_of_the_other_rows() -> void:
	var shell := await _make_shell()
	shell.open_settings()
	await _settle()
	var dialog := shell.settings_dialog()
	var grid := dialog.style_choice().get_parent()
	assert_bool(grid is GridContainer).is_true()
	assert_object(dialog.msaa_choice().get_parent()).is_same(grid)
	assert_object(dialog.taa_box().get_parent()).is_same(grid)
	var headings := PackedStringArray()
	for child in grid.get_children():
		if child is Label and (child as Label).theme_type_variation == &"PanelTitle":
			headings.append((child as Label).text)
	assert_array(headings).is_equal(["Rendering", "Sun"])
	var section := grid.get_parent()
	var limits_heading := false
	for child in section.get_children():
		limits_heading = limits_heading or (child is Label and (child as Label).text == "Diagnostics limits")
	assert_bool(limits_heading).is_true()


## Clicking the anti-aliasing list picks 8x, which the viewport takes at once and the settings file keeps; then the TAA box is clicked.
## The viewport is wired by main.gd's `wire_view`, as the scene wires it (T-144 A, review item 1).
func test_changing_the_render_rows_applies_them_at_once_and_saves_them() -> void:
	var path := _temp_path()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	var viewport := _fresh_viewport()
	_MAIN.wire_view(viewport, shell)
	shell.open_settings()
	await _settle()
	var dialog := shell.settings_dialog()
	var choice := dialog.msaa_choice()
	await _click_at(_centre_of(choice))
	await _click_at(_popup_item_point(choice.get_popup(), 3))
	assert_int(shell.settings().msaa()).is_equal(8)
	assert_int(viewport.msaa_3d).is_equal(Viewport.MSAA_8X)
	assert_int(UserSettings.new(path).msaa()).is_equal(8)
	await _click_at(_centre_of(dialog.taa_box()))
	assert_bool(shell.settings().taa()).is_true()
	assert_bool(viewport.use_taa).is_true()
	assert_bool(UserSettings.new(path).taa()).is_true()


# --- main.gd's wire_view: the real wiring, with a real shell and a viewport of the test's own ------------------------------------------

## A ribbon mode change made by real input (the Mode menu, then Wireframe) reaches the viewport's debug draw, and never the root window's.
func test_wire_view_follows_a_ribbon_mode_change_made_by_real_input() -> void:
	var shell := await _make_shell()
	var viewport := _fresh_viewport()
	var root_before := get_window().debug_draw
	_MAIN.wire_view(viewport, shell)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_DISABLED)
	var menu := _menu()
	await _click_at(menu.get_global_rect().get_center())
	await _click_at(_popup_item_point(menu.get_popup(), 1))
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_WIREFRAME)
	assert_int(get_window().debug_draw).is_equal(root_before)


## V, pressed as a key, changes the mode the same way, and the viewport follows it.
func test_wire_view_follows_the_v_key() -> void:
	var shell := await _make_shell()
	var viewport := _fresh_viewport()
	_MAIN.wire_view(viewport, shell)
	await _press_key(KEY_V)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_WIREFRAME)
	await _press_key(KEY_V)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_DISABLED)


## Wiring a fresh viewport applies the saved Wireframe and MSAA 8x at once, with no change needed after the wiring.
func test_wiring_a_fresh_viewport_applies_the_saved_wireframe_and_msaa_8x_at_once() -> void:
	var path := _temp_path()
	var saved := UserSettings.new(path)
	saved.set_view_mode(ViewState.WIREFRAME)
	saved.set_msaa(8)
	saved.save()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	var viewport := _fresh_viewport()
	_MAIN.wire_view(viewport, shell)
	assert_int(viewport.debug_draw).is_equal(Viewport.DEBUG_DRAW_WIREFRAME)
	assert_int(viewport.msaa_3d).is_equal(Viewport.MSAA_8X)
	assert_bool(viewport.use_taa).is_false()


# --- The View key, the saved mode, the menu's seam and the manifest --------------------------------------------------------------------

func test_v_cycles_the_offered_modes_and_ctrl_v_does_not() -> void:
	var shell := await _make_shell()
	await _press_key(KEY_V, true)
	assert_str(String(Session.view().mode())).is_equal("realistic")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("wireframe")
	assert_str(_menu().text).is_equal("View: Wireframe ▾")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("xray")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("diagnostics")
	assert_str(_menu().text).is_equal("View: Diagnostics ▾")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("checks")
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("realistic")
	assert_object(shell).is_not_null()


## While the Mode menu is open, V is not a shortcut (the menu is a shell window, as the dialogs are).
func test_v_does_nothing_while_the_mode_menu_is_open() -> void:
	var shell := await _make_shell()
	assert_bool(shell.show_dialog(&"view_mode_menu")).is_true()
	await _settle()
	await _press_key(KEY_V)
	assert_str(String(Session.view().mode())).is_equal("realistic")
	shell.close_dialogs()
	await _settle()


## V is a shell shortcut, so an open dialog keeps it (T-144 A, review item 5). An exclusive dialog takes the key before the shell does, so
## the gate is tested where it is decided: the shell's V handler, called with a V press, refuses it under the dialog and takes it after.
func test_v_is_refused_under_an_open_dialog_and_taken_after_it() -> void:
	var shell := await _make_shell()
	var key := InputEventKey.new()
	key.keycode = KEY_V
	key.physical_keycode = KEY_V
	key.pressed = true
	shell.open_settings()
	await _settle()
	assert_bool(shell._view_key(key)).is_false()
	assert_str(String(Session.view().mode())).is_equal("realistic")
	shell.close_dialogs()
	await _settle()
	assert_bool(shell._view_key(key)).is_true()
	assert_str(String(Session.view().mode())).is_equal("wireframe")


func test_the_mode_button_names_its_key_in_the_tooltip() -> void:
	var shell := await _make_shell()
	assert_bool(_menu().tooltip_text.begins_with("View mode")).is_true()
	assert_bool(_menu().tooltip_text.contains("(V)")).is_true()
	assert_object(shell).is_not_null()


## A saved mode is restored, and the label and the radio item say so (T-144 A, review item 5). Every mode is offered since Part C, so the
## saved Diagnostics comes back as Diagnostics, with its radio checked.
func test_a_saved_diagnostics_mode_is_restored_and_its_radio_is_checked() -> void:
	var path := _temp_path()
	var saved := UserSettings.new(path)
	saved.set_view_mode(ViewState.DIAGNOSTICS)
	saved.save()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	assert_str(String(Session.view().mode())).is_equal("diagnostics")
	assert_str(_menu().text).is_equal("View: Diagnostics ▾")
	assert_bool(_menu().get_popup().is_item_checked(3)).is_true()
	assert_bool(_menu().get_popup().is_item_checked(0)).is_false()
	assert_object(shell).is_not_null()


## The capture driver opens the Mode menu by name, with no OS input, as it opens the Recent menu (T-144 A, review item 8).
func test_the_view_mode_menu_opens_by_name_for_a_capture_shot() -> void:
	var shell := await _make_shell()
	assert_bool(shell.show_dialog(&"view_mode_menu")).is_true()
	await _settle()
	assert_bool(_menu().get_popup().visible).is_true()
	shell.close_dialogs()
	await _settle()
	assert_bool(_menu().get_popup().visible).is_false()


func test_the_engine_modes_map_back_to_their_sample_counts() -> void:
	assert_int(UserSettings.msaa_samples(Viewport.MSAA_DISABLED)).is_equal(0)
	assert_int(UserSettings.msaa_samples(UserSettings.msaa_mode(2))).is_equal(2)
	assert_int(UserSettings.msaa_samples(UserSettings.msaa_mode(4))).is_equal(4)
	assert_int(UserSettings.msaa_samples(UserSettings.msaa_mode(8))).is_equal(8)


func test_the_drawn_mode_is_wireframe_only_when_the_viewport_draws_it() -> void:
	var viewport := _fresh_viewport()
	viewport.debug_draw = Viewport.DEBUG_DRAW_WIREFRAME
	assert_str(String(_MAIN.drawn_mode(viewport))).is_equal("wireframe")
	viewport.debug_draw = Viewport.DEBUG_DRAW_DISABLED
	assert_str(String(_MAIN.drawn_mode(viewport))).is_equal("realistic")


## T-144 C review item 8: the saved Diagnostics quantity and scale are restored into Session.view() through UiShell, as the saved mode is.
func test_the_saved_quantity_and_scale_are_restored_into_the_view_through_the_shell() -> void:
	var path := _temp_path()
	var saved := UserSettings.new(path)
	saved.set_view_quantity(ViewState.GRADIENT)
	saved.set_view_scale(ViewState.LIMITS)
	saved.save()
	var shell := await _make_shell(Vector2(1600.0, 900.0), UserSettings.new(path))
	assert_str(String(Session.view().quantity())).is_equal("gradient")
	assert_str(String(Session.view().scale())).is_equal("limits")
	assert_object(shell).is_not_null()

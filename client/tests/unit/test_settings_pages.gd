extends GdUnitTestSuite
## The settings as a list of pages (T-363): each page alone in view, the ways that lead to one, and the same look rows as in the menu.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _window_size := Vector2i.ZERO
var _shells: Array[UiShell] = []


func before_test() -> void:
	_window_size = get_window().size
	get_window().size = Vector2i(1280, 720)


## The dialogs close first: the engine crashes when a shell is freed with a dialog open just after the main window was made smaller.
func after_test() -> void:
	for shell in _shells:
		if is_instance_valid(shell):
			shell.close_dialogs()
	_shells.clear()
	get_window().size = _window_size


func _make_shell() -> UiShell:
	var host := Control.new()
	host.size = Vector2(1280.0, 720.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	_shells.append(shell)
	await _settle()
	shell.use_settings(UserSettings.new(""))
	shell.open_settings()
	await _settle()
	return shell


func _settle() -> void:
	for _frame in 3:
		await get_tree().process_frame


func test_the_list_shows_one_page_at_a_time() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	assert_str(String(dialog.current_page())).is_equal("look")
	assert_int(dialog.page_list().item_count).is_equal(SettingsDialog.PAGES.size())
	for index in SettingsDialog.PAGES.size():
		dialog.page_list().select(index)
		dialog.page_list().item_selected.emit(index)
		var shown := dialog.find_children("Page_*", "VBoxContainer", true, false).filter(func(page: Control) -> bool: return page.visible)
		assert_int(shown.size()).is_equal(1)
		assert_str(String(shown[0].name)).is_equal("Page_" + String(SettingsDialog.PAGES[index]))
		assert_str((shown[0].get_child(0) as Label).text).is_equal(dialog.page_list().get_item_text(index))


func test_every_page_fits_the_window_in_every_language() -> void:
	var was := TranslationServer.get_locale()
	for locale: String in ["en", "cs", "de"]:
		TranslationServer.set_locale(locale)
		var shell := await _make_shell()
		var dialog := shell.settings_dialog()
		var size_was := dialog.size
		shell.settings().set_xr_flag(&"seated", true)  # the longest names a page can show
		dialog.vr_row().refresh()
		for mode: String in ["tram", "trolleybus", "service_road"]:
			dialog.show_diagnostics_limits(shell.settings().diagnostics_limits_by_mode(), mode)
			await _settle()
			assert_that(dialog.size).append_failure_message("%s, %s" % [mode, locale]).is_equal(size_was)
		assert_bool(Rect2(0.0, 0.0, 1280.0, 720.0).encloses(Rect2(Vector2(dialog.position), Vector2(dialog.size)))) \
				.append_failure_message("%s at %s" % [dialog.size, dialog.position]).is_true()
		for page in SettingsDialog.PAGES:
			dialog.show_page(page)
			await _settle()
			assert_that(dialog.size).append_failure_message("%s, %s" % [page, locale]).is_equal(size_was)
		var close := dialog.get_ok_button()
		assert_float(close.get_global_rect().end.x).append_failure_message("the Close button is not at the right").is_greater(dialog.size.x - 30.0)
		dialog.hide()
	TranslationServer.set_locale(was)


func test_the_main_window_changes_its_size_while_the_settings_are_open() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	for size: Vector2i in [Vector2i(960, 600), Vector2i(1600, 900), Vector2i(1280, 720)]:
		get_window().size = size
		await _settle()
		assert_bool(dialog.visible).is_true()
		dialog.show_page(SettingsDialog.PAGE_VR)
		dialog.show_page(SettingsDialog.PAGE_LOOK)
		await _settle()


func test_what_is_asked_for_opens_on_its_page() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	for way: Array in [[dialog.show_programs_row, &"programs"], [dialog.show_limit.bind("heavy_rail", "cant_mm"), &"limits"],
			[dialog.show_roots, &"folders"], [dialog.reveal.bind(dialog.rules_date_row()), &"limits"], [dialog.reveal.bind(dialog.vr_row()), &"vr"],
			[dialog.reveal.bind(dialog.distance_box()), &"view"], [dialog.reveal.bind(dialog.overpass_field()), &"maps"]]:
		(way[0] as Callable).call()
		assert_str(String(dialog.current_page())).is_equal(String(way[1]))
		await _settle()


func test_the_look_is_chosen_here_as_in_the_menu() -> void:
	var shell := await _make_shell()
	var rows := shell.settings_dialog().look_rows()
	rows.segment(LookRows.THEME, &"dark").pressed.emit()
	await _settle()
	assert_bool(shell.is_dark()).is_true()
	assert_bool(rows.segment(LookRows.THEME, &"dark").button_pressed).is_true()
	assert_str(String(shell.settings().theme())).is_equal("dark")
	rows.segment(LookRows.PANELS, UiPreset.SANDBOX).pressed.emit()
	await _settle()
	assert_bool(shell.panel(UiShell.PANEL_LAYERS).is_floating()).is_true()
	assert_bool(rows.opacity_slider().is_visible_in_tree()).is_true()
	assert_bool(shell.settings_dialog().visible).is_true()


func test_the_foot_says_where_a_choice_is_kept() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	var kept := dialog.find_child("Kept", true, false) as Label
	assert_str(kept.text).is_equal("Applies at once. Kept on this computer, not in the project.")
	dialog.show_page(SettingsDialog.PAGE_SUN)
	assert_str(kept.text).is_equal("Kept with the project.")


func test_the_arrows_choose_a_page_when_the_window_opens() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	assert_object(dialog.gui_get_focus_owner()).is_same(dialog.page_list())
	var down := InputEventKey.new()
	down.keycode = KEY_DOWN
	down.pressed = true
	dialog.push_input(down)
	assert_str(String(dialog.current_page())).is_equal("view")
	dialog.hide()
	dialog.popup_centered()
	dialog.show_roots()
	await _settle()
	assert_object(dialog.gui_get_focus_owner()).is_same(dialog.roots_box().new_name_field())


func test_the_settings_open_with_what_is_kept_and_what_the_menu_chose() -> void:
	var shell := await _make_shell()
	var rows := shell.settings_dialog().look_rows()
	assert_bool(rows.segment(LookRows.THEME, &"light").button_pressed).is_true()
	assert_bool(rows.segment(LookRows.PANELS, UiPreset.ENGINEERING).button_pressed).is_true()
	shell.settings_dialog().hide()
	shell.ribbon().look_menu().rows().chosen.emit(LookRows.THEME, &"paper")
	shell.ribbon().look_menu().rows().chosen.emit(LookRows.ACCENT, &"teal")
	shell.open_settings()
	assert_bool(rows.segment(LookRows.THEME, &"paper").button_pressed).is_true()
	assert_bool(rows.segment(LookRows.ACCENT, &"teal").button_pressed).is_true()


func test_the_server_of_the_maps_is_shown_when_a_download_asks_for_it() -> void:
	var shell := await _make_shell()
	var fetch := shell.find_child("ProviderReimportDialog", true, false) as ProviderReimportDialog
	fetch.settings_requested.emit()
	assert_str(String(shell.settings_dialog().current_page())).is_equal("maps")


func test_a_page_name_is_readable_in_every_theme() -> void:
	for look: StringName in CoypuLook.THEMES:
		for accent: StringName in CoypuLook.ACCENTS:
			for over_view: bool in [false, true]:
				var theme := ShellTheme.of(look, accent, &"calm", over_view)
				var ink := theme.get_color(&"font_selected_color", &"ItemList").get_luminance()
				for state: StringName in [&"selected", &"selected_focus", &"hovered", &"hovered_selected", &"hovered_selected_focus"]:
					var ground := (theme.get_stylebox(state, &"PageList") as StyleBoxFlat).bg_color.get_luminance()
					assert_float(absf(ink - ground)).append_failure_message("%s %s %s" % [look, accent, state]).is_greater(0.4)


func test_tab_goes_from_the_list_into_the_page() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	var press := InputEventKey.new()
	press.keycode = KEY_TAB
	press.pressed = true
	dialog.push_input(press)
	assert_bool(dialog.look_rows().is_ancestor_of(dialog.gui_get_focus_owner())).is_true()


## An exclusive window would block the close button of the main window (T-363).
func test_a_press_outside_closes_the_settings_and_keeps_what_was_typed() -> void:
	var shell := await _make_shell()
	var dialog := shell.settings_dialog()
	assert_bool(dialog.exclusive).is_false()
	dialog.reveal(dialog.overpass_field())
	dialog.overpass_field().grab_focus()
	dialog.overpass_field().text = "https://example.org/api/interpreter"
	shell.open_settings()
	assert_str(dialog.overpass_field().text).append_failure_message("a second opening read the field again").contains("example.org")
	var reached := [false]
	var behind := Button.new()
	shell.add_child(behind)
	behind.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	behind.button_down.connect(func() -> void: reached[0] = true)
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = Vector2(2.0, 2.0)
	press.global_position = press.position
	get_tree().root.push_input(press)
	await _settle()
	assert_bool(dialog.visible).is_false()
	assert_bool(reached[0]).append_failure_message("the press that closes the window went on to what is behind it").is_false()
	assert_str(shell.settings().overpass_endpoint()).is_equal("https://example.org/api/interpreter")
	assert_object(get_tree().root.find_child("OutsidePress", false, false)).is_null()


func test_a_key_outside_does_nothing_and_escape_closes() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	for code: Key in [KEY_DELETE, KEY_ESCAPE]:
		assert_bool(dialog.visible).is_true()
		var key := InputEventKey.new()
		key.keycode = code
		key.pressed = true
		(get_tree().root.find_child("OutsidePress", false, false) as OutsidePress)._input(key)
		assert_bool(get_tree().root.is_input_handled()).is_true()
	assert_bool(dialog.visible).is_false()


func test_a_prompt_that_blocks_the_window_closes_the_settings() -> void:
	var shell := await _make_shell()
	shell.settings_dialog().gui_release_focus()
	get_window().grab_focus()  # the prompt opens while the settings do not have the keyboard
	var prompt := ConfirmationDialog.new()
	shell.add_child(prompt)
	prompt.popup_centered()
	await _settle()
	assert_bool(shell.settings_dialog().visible).is_false()
	assert_bool(prompt.visible).is_true()
	prompt.hide()


func test_a_picker_of_the_settings_is_answered_first_and_does_not_close_them() -> void:
	var dialog := (await _make_shell()).settings_dialog()
	var picker := FileDialog.new()
	picker.use_native_dialog = false
	dialog.add_child(picker)
	picker.popup_centered()
	await _settle()
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	(get_tree().root.find_child("OutsidePress", false, false) as OutsidePress)._input(press)
	assert_bool(dialog.visible).is_true()
	picker.hide()
	await _settle()
	assert_bool(dialog.visible).is_true()


func test_another_project_closes_the_settings_and_the_same_one_does_not() -> void:
	var shell := await _make_shell()
	EventBus.project_changed.emit()
	assert_bool(shell.settings_dialog().visible).is_true()
	shell._settings_project = "another"
	EventBus.project_changed.emit()
	assert_bool(shell.settings_dialog().visible).is_false()

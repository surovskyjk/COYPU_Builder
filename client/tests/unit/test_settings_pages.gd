extends GdUnitTestSuite
## The settings as a list of pages (T-363): each page alone in view, the ways that lead to one, and the same look rows as in the menu.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"


func _make_shell() -> UiShell:
	var host := Control.new()
	host.size = Vector2(1280.0, 720.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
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

extends GdUnitTestSuite
## The menu Appearance (T-362): what it shows, that a choice shows at once and is kept, and that older settings keep their look.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _path := ""


func before_test() -> void:
	_path = "user://t362_%d.cfg" % Time.get_ticks_usec()


func after_test() -> void:
	if FileAccess.file_exists(_path):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_path))


func _make_shell(width := 1280.0) -> UiShell:
	var host := Control.new()
	host.size = Vector2(width, 720.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	shell.use_settings(UserSettings.new(_path))
	return shell


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _choose(shell: UiShell, what: StringName, id: StringName) -> void:
	shell.ribbon().look_menu().rows().segment(what, id).button_pressed = true
	shell.ribbon().look_menu().rows().segment(what, id).pressed.emit()
	await _settle()


func test_the_menu_stands_at_the_right_end_of_every_tab_and_works_without_a_project() -> void:
	var shell := await _make_shell()
	var menu := shell.ribbon().look_menu()
	shell.ribbon().set_project_open(false)
	for tab in shell.ribbon().tab_ids():
		shell.ribbon().set_active_tab(tab)
		await _settle()
		assert_bool(menu.is_visible_in_tree()).append_failure_message(String(tab)).is_true()
		assert_bool(menu.disabled).is_false()
		assert_float(menu.get_global_rect().end.x).is_between(1000.0, 1280.0)


func test_it_opens_inside_the_window_with_the_choices_marked_and_the_keyboard_on_the_theme() -> void:
	var shell := await _make_shell()
	var menu := shell.ribbon().look_menu()
	menu.toggle()
	await _settle()
	assert_bool(menu.is_open()).is_true()
	assert_bool(shell.ribbon().has_open_menu()).is_true()
	for pair: Array in [[LookRows.LANGUAGE, &"system"], [LookRows.THEME, &"light"], [LookRows.ACCENT, &"blue"], [LookRows.CHARTS, &"calm"],
			[LookRows.PANELS, UiPreset.ENGINEERING]]:
		assert_bool(menu.rows().segment(pair[0], pair[1]).button_pressed).append_failure_message(str(pair)).is_true()
	assert_bool(menu.rows().segment(LookRows.THEME, &"light").has_focus()).is_true()
	assert_bool(menu.rows().opacity_slider().is_visible_in_tree()).is_false()
	assert_float(float(menu.popup().size.x)).is_less(800.0)
	assert_float(float(menu.popup().size.y)).is_less(600.0)
	menu.toggle()
	assert_bool(menu.is_open()).is_false()


func test_a_choice_shows_at_once_and_is_kept() -> void:
	var shell := await _make_shell()
	shell.ribbon().look_menu().toggle()
	await _choose(shell, LookRows.THEME, &"contrast")
	await _choose(shell, LookRows.ACCENT, &"teal")
	await _choose(shell, LookRows.CHARTS, &"mono")
	var theme := shell.theme as ShellTheme
	assert_array([theme.look, theme.accent, theme.palette, theme.floating]).is_equal([&"contrast", &"teal", &"mono", false])
	assert_bool(shell.ribbon().look_menu().is_open()).append_failure_message("the menu closed with a choice").is_true()

	var restart := await _make_shell()
	theme = restart.theme as ShellTheme
	assert_array([theme.look, theme.accent, theme.palette]).is_equal([&"contrast", &"teal", &"mono"])


func test_the_panels_place_leaves_the_theme_and_brings_the_translucency() -> void:
	var shell := await _make_shell()
	var menu := shell.ribbon().look_menu()
	menu.toggle()
	await _choose(shell, LookRows.PANELS, UiPreset.SANDBOX)
	assert_bool(shell.panel(UiShell.PANEL_LAYERS).is_floating()).is_true()
	assert_str(String(shell.look())).is_equal("light")
	assert_bool(menu.rows().opacity_slider().is_visible_in_tree()).is_true()
	assert_bool(menu.rows().segment(LookRows.PANELS, UiPreset.SANDBOX).has_focus()).append_failure_message("the keyboard was lost").is_true()
	menu.rows().opacity_slider().value = 0.5
	assert_float(shell.panel_opacity()).is_equal_approx(0.5, 1e-6)
	menu.toggle()
	var restart := await _make_shell()
	assert_float(restart.panel_opacity()).is_equal_approx(0.5, 1e-6)
	assert_str(String(restart.look())).is_equal("light")
	assert_bool(restart.panel(UiShell.PANEL_LAYERS).is_floating()).is_true()


func test_a_file_from_before_keeps_its_dark_look_over_the_view() -> void:
	var config := ConfigFile.new()
	config.set_value("interface", "preset", "sandbox")
	config.save(_path)
	var shell := await _make_shell()
	assert_str(String(shell.look())).is_equal("dark")
	assert_bool(shell.is_dark()).is_true()
	shell.ribbon().look_menu().toggle()
	await _settle()
	assert_bool(shell.ribbon().look_menu().rows().segment(LookRows.THEME, &"dark").button_pressed).is_true()
	await _choose(shell, LookRows.PANELS, UiPreset.ENGINEERING)
	assert_str(String(shell.look())).is_equal("dark")


func test_settings_refuse_an_unknown_look() -> void:
	var settings := UserSettings.new(_path)
	settings.set_theme(&"pink")
	settings.set_accent(&"red")
	settings.set_chart_colours(&"rainbow")
	assert_array([settings.theme(), settings.accent(), settings.chart_colours()]).is_equal([&"", &"blue", &"calm"])
	var config := ConfigFile.new()
	config.set_value("interface", "theme", "pink")
	config.set_value("interface", "accent", 7)
	config.save(_path)
	settings = UserSettings.new(_path)
	assert_array([settings.theme(), settings.accent()]).is_equal([&"", &"blue"])


func test_an_open_menu_follows_a_change_made_elsewhere() -> void:
	var shell := await _make_shell()
	shell.ribbon().look_menu().toggle()
	await _settle()
	shell.apply_colours(&"paper", &"violet", &"mono")
	var rows := shell.ribbon().look_menu().rows()
	for pair: Array in [[LookRows.THEME, &"paper"], [LookRows.ACCENT, &"violet"], [LookRows.CHARTS, &"mono"]]:
		assert_bool(rows.segment(pair[0], pair[1]).button_pressed).append_failure_message(str(pair)).is_true()


func test_the_system_theme_is_light_or_dark() -> void:
	var shell := await _make_shell()
	shell.apply_colours(UserSettings.THEME_SYSTEM, &"blue", &"calm")
	assert_str(String(shell.look())).is_equal("dark" if DisplayServer.is_dark_mode() else "light")


func test_no_segment_moves_when_it_is_chosen() -> void:
	var shell := await _make_shell()
	shell.ribbon().look_menu().toggle()
	await _settle()
	var rows := shell.ribbon().look_menu().rows()
	for row: Array in [[LookRows.THEME, &"paper", &"system"], [LookRows.ACCENT, &"violet", &"graphite"], [LookRows.CHARTS, &"colourful", &"mono"]]:
		var before := rows.segment(row[0], row[2]).get_global_rect()
		await _choose(shell, row[0], row[1])
		assert_float(rows.segment(row[0], row[2]).global_position.x).append_failure_message(str(row)).is_equal_approx(before.position.x, 0.1)
		await _choose(shell, row[0], row[2])
		assert_float(rows.segment(row[0], row[2]).size.x).append_failure_message(str(row)).is_equal_approx(before.size.x, 0.1)


func test_the_chart_colours_reach_the_profile_and_the_strip() -> void:
	var made := ShellTheme.of(&"light", &"blue", &"colourful", false)
	assert_bool(made.get_color(&"speed", &"TimelineScrub") == CoypuTokens.series(&"light", &"colourful")[0]).is_true()
	assert_bool(made.get_color(&"ground", &"ProfilePanel") == CoypuTokens.series(&"light", &"colourful")[1]).is_true()
	var mono := ShellTheme.of(&"light", &"blue", &"mono", false)
	for name: StringName in [&"rail", &"ground", &"cut", &"fill", &"structure", &"tier_I100", &"tier_I130", &"tier_I150", &"tier_K"]:
		assert_float(mono.get_color(name, &"ProfilePanel").s).append_failure_message(name).is_less(0.01)
	assert_object(ShellTheme.of(&"light", &"blue", &"mono", false)).is_same(mono)

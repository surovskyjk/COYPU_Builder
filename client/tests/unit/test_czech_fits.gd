extends GdUnitTestSuite
## The Czech texts fit where the English ones do (T-307), by minimum sizes in a window of 1280 by 800 px: every tab of the ribbon in both
## styles, the docks at their default widths, and every dialog that opens without data.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _WINDOW := Vector2i(1280, 800)

var _before := Vector2i.ZERO


func before_test() -> void:
	_before = get_window().size
	get_window().size = _WINDOW
	TranslationServer.set_locale("cs")


func after_test() -> void:
	TranslationServer.set_locale("en")
	get_window().size = _before


func _shell() -> UiShell:
	var host := Control.new()
	host.size = Vector2(_WINDOW)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	# The addons' own editors and groups, as the app adds them.
	var world := SubViewport.new()
	host.add_child(world)
	var library := LibraryEditor.new()
	host.add_child(library)
	library.setup(null, world, null)
	var systems := SystemsEditor.new()
	host.add_child(systems)
	systems.setup(null, world, shell, library)
	(shell.ribbon().added_group(Ribbon.SYSTEMS_GROUP) as SystemsGroup).set_rules(SystemsText.KINDS.map(func(kind: String) -> Dictionary:
		return {"kind": kind, "name": kind, "ref": kind.sha256_text(), "sha256": kind.sha256_text(), "available": true}))
	var cables := CableEditor.new()
	host.add_child(cables)
	cables.setup(null, world, shell)
	var topics := ReviewGroup.new()
	topics.set_open_count(1234)
	shell.ribbon().add_group(Ribbon.REVIEW_TOPICS_GROUP, Ribbon.TAB_REVIEW, topics)
	shell.ribbon().add_group(Ribbon.QUANTITIES_GROUP, Ribbon.TAB_REVIEW, QuantitiesGroup.new())
	await _settle()
	return shell


func _settle() -> void:
	for _i in 3:
		await get_tree().process_frame


func _button_texts(ribbon: Ribbon) -> String:
	var out := PackedStringArray()
	for button: Button in ribbon.find_children("*", "Button", true, false):
		if button.is_visible_in_tree() and not button.text.is_empty():
			out.append("%s %d" % [button.text.replace("\n", "/"), roundi(button.size.x)])
	return ", ".join(out)


func test_every_ribbon_tab_fits_in_both_styles() -> void:
	var shell := await _shell()
	var ribbon := shell.ribbon()
	assert_str(ribbon.tab_button(Ribbon.TAB_DRAWINGS).text).is_equal("Výkresy")
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		var limit := _WINDOW.x - 24.0 if preset == &"engineering" else float(_WINDOW.x)
		for tab in ribbon.tab_ids():
			ribbon.set_active_tab(tab)
			await _settle()
			var width := ribbon.get_combined_minimum_size().x
			assert_float(width).append_failure_message("%s in %s is %.0f px wide: %s" % [tab, preset, width, _button_texts(ribbon)]).is_less_equal(limit)


func test_the_shell_keeps_its_window_and_its_view() -> void:
	var shell := await _shell()
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		await _settle()
		assert_float(shell.get_combined_minimum_size().x).append_failure_message(preset).is_less_equal(float(_WINDOW.x))
		assert_float(shell.get_combined_minimum_size().y).append_failure_message(preset).is_less_equal(float(_WINDOW.y))


## Each window's smallest size with its contents, in both styles.
func test_every_dialog_of_the_shell_fits_the_window() -> void:
	var shell := await _shell()
	var windows: Array[Window] = []
	for window: Window in shell.get_parent().find_children("*", "Window", true, false):
		if window is AcceptDialog and not window is FileDialog:
			windows.append(window)
	assert_int(windows.size()).is_greater(8)
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		for window in windows:
			window.popup(Rect2i(Vector2i.ZERO, window.min_size.max(Vector2i(600, 400))))
			await _settle()
			var least := window.get_contents_minimum_size().max(Vector2(window.min_size))
			window.hide()
			var said := "%s “%s” in %s needs %s" % [window.name, window.title, preset, least]
			assert_float(least.x).append_failure_message(said).is_less_equal(float(_WINDOW.x))
			assert_float(least.y).append_failure_message(said).is_less_equal(float(_WINDOW.y))

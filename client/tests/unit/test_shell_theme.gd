extends GdUnitTestSuite
## The interface theme built from the manual's values (T-345): complete in every look, readable, and one place for all of them.

const _PATHS := {
	"res://addons/coypu_shell/ui/theme/engineering_theme.tres": [&"light", false],
	"res://addons/coypu_shell/ui/theme/sandbox_theme.tres": [&"dark", true],
}
const _READABLE := 4.5
const _TEXTS: Array[StringName] = [&"ink", &"ink_soft", &"accent", &"warning", &"error", &"ok"]


static func _contrast(a: Color, b: Color) -> float:
	var one := _light_of(a)
	var two := _light_of(b)
	return (maxf(one, two) + 0.05) / (minf(one, two) + 0.05)


static func _light_of(colour: Color) -> float:
	var linear := colour.srgb_to_linear()
	return 0.2126 * linear.r + 0.7152 * linear.g + 0.0722 * linear.b


func _every_look() -> Array[ShellTheme]:
	var made: Array[ShellTheme] = []
	for look in CoypuLook.THEMES:
		for accent in CoypuLook.ACCENTS:
			for palette in CoypuLook.PALETTES:
				var theme := ShellTheme.new()
				theme.look = look
				theme.accent = accent
				theme.palette = palette
				made.append(theme)
	return made


func test_the_two_files_name_a_look_and_hold_no_colour() -> void:
	for path: String in _PATHS:
		var theme := load(path) as ShellTheme
		assert_object(theme).is_not_null()
		assert_str(String(theme.look)).is_equal(String(_PATHS[path][0]))
		assert_bool(theme.floating).is_equal(_PATHS[path][1])
		assert_str(FileAccess.get_file_as_string(path)).not_contains("Color(")


func test_text_is_readable_in_every_look() -> void:
	for theme in _every_look():
		var c := CoypuLook.colours(theme.look, theme.accent, theme.palette)
		for name in _TEXTS:
			for ground: StringName in [&"surface", &"sunken"]:
				var ratio := _contrast(c[name], c[ground])
				assert_float(ratio).override_failure_message("%s %s: %s on %s is %.2f" % [theme.look, theme.accent, name, ground, ratio]).is_greater_equal(_READABLE)
		assert_float(_contrast(c[&"ink"], c[&"soft"])).is_greater_equal(_READABLE)
		assert_float(_contrast(theme.get_color(&"font_color", &"PrimaryButton"), c[&"fill"])).is_greater_equal(_READABLE)
		assert_float(_contrast(theme.get_color(&"font_color", &"TooltipLabel"), c[&"ink"])).is_greater_equal(_READABLE)
		assert_float(_contrast(theme.get_color(&"title_color", &"Window"), (theme.get_stylebox(&"embedded_border", &"Window") as StyleBoxFlat).bg_color)) \
				.is_greater_equal(_READABLE)


func test_a_warning_is_told_from_the_text_and_from_an_error_in_every_look() -> void:
	for theme in _every_look():
		var warning := theme.get_color(&"font_color", &"WarningLabel")
		assert_bool(warning.is_equal_approx(theme.get_color(&"font_color", &"Label"))).is_false()
		assert_bool(warning.is_equal_approx(theme.get_color(&"font_color", &"ErrorLabel"))).is_false()


func test_cut_fill_and_formation_stay_apart_in_every_look() -> void:
	for theme in _every_look():
		var cut := theme.get_color(&"cut", &"ProfilePanel")
		var fill := theme.get_color(&"fill", &"ProfilePanel")
		var formation := theme.get_color(&"formation", &"ProfilePanel")
		for pair: Array in [[cut, fill], [formation, fill], [formation, cut]]:
			var far := Vector3(pair[0].r - pair[1].r, pair[0].g - pair[1].g, pair[0].b - pair[1].b).length()
			assert_float(far).override_failure_message("%s %s: %s and %s" % [theme.look, theme.accent, pair[0], pair[1]]).is_greater(0.09)


func test_the_speed_tiers_and_the_lines_of_a_profile_stay_apart_in_every_look() -> void:
	for theme in _every_look():
		for group: Array in [[&"tier_I100", &"tier_I130", &"tier_I150", &"tier_K"], [&"rail", &"ground", &"formation", &"structure"],
				[&"handle", &"handle_locked", &"handle_selected"]]:
			for index in group.size():
				for other in index:
					var a := theme.get_color(group[index], &"ProfilePanel")
					var b := theme.get_color(group[other], &"ProfilePanel")
					var far := Vector3(a.r - b.r, a.g - b.g, a.b - b.b).length()
					assert_float(far).override_failure_message("%s %s: %s and %s" % [theme.look, theme.accent, group[index], group[other]]) \
							.is_greater(0.15)


func test_a_panel_reads_the_colour_of_the_look_it_has_now() -> void:
	var panel: Control = auto_free(Control.new())
	assert_bool(CoypuLook.of(panel, &"error") == CoypuLook.light(&"error")).is_true()
	var theme := ShellTheme.new()
	theme.look = &"dark"
	panel.theme = theme
	assert_bool(CoypuLook.of(panel, &"error") == CoypuLook.dark(&"error")).is_true()
	assert_bool(CoypuLook.of(null, &"error") == CoypuLook.light(&"error")).is_true()


func test_a_stored_mark_shows_on_the_light_and_on_the_dark_ground() -> void:
	for ground: Color in [CoypuLook.light(&"surface"), CoypuLook.dark(&"surface")]:
		assert_float(_contrast(CoypuLook.anywhere(), ground)).is_greater_equal(3.0)


func test_both_files_hold_the_same_names() -> void:
	var names: Array[PackedStringArray] = []
	for path: String in _PATHS:
		var theme := load(path) as ShellTheme
		var held := PackedStringArray()
		for kind in theme.get_type_list():
			for name in theme.get_color_list(kind):
				held.append(kind + "/" + name)
			for name in theme.get_stylebox_list(kind):
				held.append(kind + ":" + name)
		held.sort()
		names.append(held)
	assert_array(Array(names[0])).is_equal(Array(names[1]))


func test_a_change_of_the_look_builds_the_theme_again() -> void:
	var theme := ShellTheme.new()
	assert_bool(theme.get_color(&"font_color", &"Label") == CoypuTokens.THEMES[&"light"][&"ink"]).is_true()
	theme.look = &"dark"
	assert_bool(theme.get_color(&"font_color", &"Label") == CoypuTokens.THEMES[&"dark"][&"ink"]).is_true()
	theme.accent = &"teal"
	assert_bool((theme.get_stylebox(&"normal", &"PrimaryButton") as StyleBoxFlat).bg_color == CoypuTokens.ACCENTS_DARK[&"teal"][&"fill"]).is_true()


func test_the_font_is_the_manuals_and_has_the_signs_the_app_writes() -> void:
	for strong: bool in [false, true]:
		var font := CoypuLook.font(strong)
		assert_str(font.get_font_name()).starts_with(CoypuTokens.FONT_UI)
		for sign: String in ["ř", "Ů", "ß", "‰", "≤", "−", "×", "·", "…"]:
			assert_bool(font.has_char(sign.unicode_at(0))).override_failure_message(sign).is_true()


func test_a_panel_without_a_theme_has_the_light_looks_colours() -> void:
	var light := ShellTheme.new()
	for item: StringName in CoypuLook.profile():
		assert_bool(light.get_color(item, &"ProfilePanel").is_equal_approx(CoypuLook.profile()[item])).override_failure_message(item).is_true()

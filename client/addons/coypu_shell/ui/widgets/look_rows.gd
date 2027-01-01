class_name LookRows
extends GridContainer
## The choices of the interface's look (T-362): the language, the theme, the accent, the chart colours and the panels' place, each a row of
## segments. It keeps nothing: the shell shows the values with [method show_values] and does what [signal chosen] says.

signal chosen(what: StringName, id: StringName)
signal opacity_changed(value: float)

const LANGUAGE := &"language"
const THEME := &"theme"
const ACCENT := &"accent"
const CHARTS := &"charts"
const PANELS := &"panels"
const NOTE_PX := 440.0
const _ICON_STATES: Array[StringName] = [
	&"icon_normal_color", &"icon_hover_color", &"icon_pressed_color", &"icon_hover_pressed_color", &"icon_focus_color"]

var _segments := {}  # what -> {id: Button}
var _language_note := _note("")
var _opacity := HSlider.new()
var _opacity_value := Label.new()
var _opacity_row := HBoxContainer.new()


static func theme_names() -> Dictionary:
	return {
		&"light": TranslationServer.translate("Light", "theme"), &"paper": TranslationServer.translate("Paper", "theme"),
		&"dark": TranslationServer.translate("Dark", "theme"), &"contrast": TranslationServer.translate("Contrast", "theme"),
		UserSettings.THEME_SYSTEM: TranslationServer.translate("As the system"),
	}


static func accent_names() -> Dictionary:
	return {
		&"blue": TranslationServer.translate("Blue", "accent"), &"teal": TranslationServer.translate("Teal", "accent"),
		&"violet": TranslationServer.translate("Violet", "accent"), &"graphite": TranslationServer.translate("Graphite", "accent"),
	}


static func chart_names() -> Dictionary:
	return {
		&"calm": TranslationServer.translate("Calm", "chart colours"), &"colourful": TranslationServer.translate("Colours", "chart colours"),
		&"mono": TranslationServer.translate("Black and white", "chart colours"),
	}


static func over_note() -> String:
	return TranslationServer.translate("Over the view: the 3D fills the window and the panels lie on it.")


func _init() -> void:
	name = "LookRows"
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	columns = 2
	add_theme_constant_override(&"h_separation", 16)
	add_theme_constant_override(&"v_separation", 4)
	var languages := {}
	var named := SettingsDialog.language_names()
	for code: String in ["cs", "en", "de", UserSettings.LANGUAGE_SYSTEM]:
		languages[StringName(code)] = named[code]
	_add_row(LANGUAGE, tr("Language"), languages, _language_note)
	_add_row(THEME, tr("Theme", "interface"), theme_names())
	_add_row(ACCENT, tr("Accent colour"), accent_names())
	_add_row(CHARTS, tr("Chart colours"), chart_names(), _note(tr("Warnings and errors always have the same colour, so nobody mistakes them.")))
	var places := {}
	for id in UiPreset.ids():
		places[id] = UiPreset.builtin(id).display_name
	_add_row(PANELS, tr("Panels", "where they stand"), places, _note(over_note()))
	_build_opacity()


func _add_row(what: StringName, title: String, names: Dictionary, note: Label = null) -> void:
	var label := Label.new()
	label.text = title
	label.custom_minimum_size.y = CoypuTokens.CONTROL_NORMAL
	label.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	add_child(label)
	var cell := VBoxContainer.new()
	cell.add_theme_constant_override(&"separation", 2)
	add_child(cell)
	var row := HBoxContainer.new()
	row.name = "Row_" + String(what)
	row.add_theme_constant_override(&"separation", -1)
	cell.add_child(row)
	var group := ButtonGroup.new()
	var made := {}
	for id: StringName in names:
		var button := Button.new()
		button.name = String(id)
		button.text = names[id]
		button.accessibility_name = "%s: %s" % [title, names[id]]
		button.theme_type_variation = &"SegmentButton"
		button.toggle_mode = true
		button.button_group = group
		button.custom_minimum_size.y = CoypuTokens.CONTROL_NORMAL
		button.pressed.connect(chosen.emit.bind(what, id))
		button.toggled.connect(_strengthen.bind(button).unbind(1))
		row.add_child(button)
		made[id] = button
	_segments[what] = made
	if note != null:
		cell.add_child(note)
	var below := Control.new()
	below.custom_minimum_size.y = 4.0
	cell.add_child(below)


func _build_opacity() -> void:
	_opacity_row.name = "Opacity"
	_opacity_row.add_theme_constant_override(&"separation", 10)
	var label := Label.new()
	label.text = tr("Panel translucency")
	_opacity_row.add_child(label)
	_opacity.min_value = UiPreset.OPACITY_MIN
	_opacity.max_value = UiPreset.OPACITY_MAX
	_opacity.step = 0.01
	_opacity.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_opacity.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_opacity.accessibility_name = label.text
	_opacity.value_changed.connect(func(value: float) -> void:
		_show_opacity()
		opacity_changed.emit(value))
	_opacity_row.add_child(_opacity)
	_opacity_value.custom_minimum_size.x = 48.0
	_opacity_value.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_opacity_row.add_child(_opacity_value)
	_opacity_row.visible = false
	(_segments[PANELS].values()[0] as Button).get_parent().get_parent().add_child(_opacity_row)


## Shows the choices `{what: id}` in the theme `look`, without emitting anything.
func show_values(values: Dictionary, look: StringName, opacity: float) -> void:
	for what: StringName in values:
		for id: StringName in _segments[what]:
			(_segments[what][id] as Button).set_pressed_no_signal(id == values[what])
			_strengthen(_segments[what][id])
	_language_note.text = SettingsDialog.language_note_for(String(values[LANGUAGE]))
	_opacity.set_value_no_signal(UiPreset.clamp_opacity(opacity))
	_show_opacity()
	_opacity_row.visible = values[PANELS] == UiPreset.SANDBOX
	for id in CoypuLook.ACCENTS:
		_give_icon(segment(ACCENT, id), _square(CoypuTokens.colours(look, id)[&"fill"]))
	for id in CoypuLook.PALETTES:
		var c := CoypuLook.colours(look, values[ACCENT], id)
		_give_icon(segment(CHARTS, id), _two_lines(c[&"series_1"], c[&"series_2"]))


func segment(what: StringName, id: StringName) -> Button:
	return _segments[what].get(id)


func language_note() -> Label:
	return _language_note


func opacity_slider() -> HSlider:
	return _opacity


## Gives the keyboard to the chosen theme.
func focus_first() -> void:
	for button: Button in _segments[THEME].values():
		if button.button_pressed:
			button.grab_focus()


func _show_opacity() -> void:
	_opacity_value.text = tr("%s %%") % Fmt.count(roundi(_opacity.value * 100.0))


## The chosen segment has strong letters; each keeps the room for them, so none moves.
func _strengthen(button: Button) -> void:
	var strong := CoypuLook.font(true)
	if button.button_pressed:
		button.add_theme_font_override(&"font", strong)
	else:
		button.remove_theme_font_override(&"font")
	var extra := strong.get_string_size(button.text, HORIZONTAL_ALIGNMENT_LEFT, -1, CoypuTokens.SIZE_LABEL).x
	var picture := 0.0 if button.icon == null else button.icon.get_size().x + button.get_theme_constant(&"h_separation")
	button.custom_minimum_size.x = ceilf(extra + picture) + 22.0


func _give_icon(button: Button, picture: Texture2D) -> void:
	button.icon = picture
	button.add_theme_constant_override(&"icon_max_width", 0)  # the theme's limit is for the ribbon's square icons
	for state in _ICON_STATES:
		button.add_theme_color_override(state, Color.WHITE)
	_strengthen(button)


static func _square(colour: Color) -> Texture2D:
	return _drawing('<rect width="12" height="12" rx="2" fill="#%s"/>' % colour.to_html(false), Vector2i(12, 12))


static func _two_lines(first: Color, second: Color) -> Texture2D:
	return _drawing('<path d="M0 3h34" stroke="#%s" stroke-width="2"/><path d="M0 10h34" stroke="#%s" stroke-width="2" stroke-dasharray="7 3"/>'
			% [first.to_html(false), second.to_html(false)], Vector2i(34, 13))


static func _drawing(inside: String, size: Vector2i) -> Texture2D:
	var picture := Image.new()
	picture.load_svg_from_string('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">%s</svg>' % [size.x, size.y, inside], 3.0)
	picture.generate_mipmaps()
	var texture := ImageTexture.create_from_image(picture)
	texture.set_size_override(size)
	return texture


static func _note(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"HintLabel"
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size.x = NOTE_PX
	return label

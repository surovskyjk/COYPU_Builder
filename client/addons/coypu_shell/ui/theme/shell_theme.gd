@tool
class_name ShellTheme
extends Theme
## The theme of the interface, built from the COYPU manual (T-345). The two `.tres` files beside it only say which look they are, so a colour
## or a font stands in one place, [CoypuTokens]. The sizes of the boxes are Builder's own: they hold the layout.
##
## Setting a property builds the theme again, and every control that uses it follows.

@export var look: StringName = &"light":
	set(value):
		look = value
		_build()
@export var accent: StringName = &"blue":
	set(value):
		accent = value
		_build()
@export var palette: StringName = &"calm":
	set(value):
		palette = value
		_build()
## The panels float over the 3D view as cards: round corners and a shadow.
@export var floating := false:
	set(value):
		floating = value
		_build()

const _SHELL_ICONS := "res://addons/coypu_shell/assets/icons/"
const _TITLE_BAR_PX := 36

var _c := {}
var _waiting := false  # while [method of] sets several properties

## The themes made by [method of], by their choices: a panel keeps its theme when the same look comes back.
static var _made := {}


## The theme of these choices (T-362). The two that name no choice of the user are the `.tres` files.
static func of(look_name: StringName, accent_name: StringName, palette_name: StringName, over_view: bool) -> ShellTheme:
	if accent_name == &"blue" and palette_name == &"calm":
		if look_name == &"light" and not over_view:
			return load(UiPreset.THEME_PATHS[UiPreset.ENGINEERING]) as ShellTheme
		if look_name == &"dark" and over_view:
			return load(UiPreset.THEME_PATHS[UiPreset.SANDBOX]) as ShellTheme
	var key := [look_name, accent_name, palette_name, over_view]
	if not _made.has(key):
		var theme := ShellTheme.new()
		theme._waiting = true
		theme.look = look_name
		theme.accent = accent_name
		theme.palette = palette_name
		theme.floating = over_view
		theme._waiting = false
		theme._build()
		_made[key] = theme
	return _made[key]


func _init() -> void:
	_build()


func _build() -> void:
	if _waiting:
		return
	_c = CoypuLook.colours(look, accent, palette)
	default_font = CoypuLook.font()
	default_font_size = CoypuTokens.SIZE_TEXT
	_labels()
	_panels()
	_buttons()
	_ticks()
	_fields()
	_sliders()
	_windows()
	_lists()
	_tabs()
	_drawings()


func _labels() -> void:
	set_color(&"font_color", &"Label", _c.ink)
	for kind: Array in [
		[&"MutedLabel", _c.ink_soft, 0], [&"HintLabel", _c.ink_soft, CoypuTokens.SIZE_LABEL], [&"ErrorLabel", _c.error, 0],
		[&"WarningLabel", _c.warning, 0], [&"SuccessLabel", _c.ok, 0], [&"GroupCaption", _c.ink_soft, CoypuTokens.SIZE_NOTE],
		[&"PanelTitle", _c.ink, CoypuTokens.SIZE_TEXT], [&"PageTitle", _c.ink, CoypuTokens.SIZE_TITLE], [&"StatusLabel", _c.ink_soft, CoypuTokens.SIZE_LABEL],
		[&"AppName", _c.ink, CoypuTokens.SIZE_VALUE], [&"AppNameLight", _c.ink, CoypuTokens.SIZE_VALUE],
	]:
		set_type_variation(kind[0], &"Label")
		set_color(&"font_color", kind[0], kind[1])
		if kind[2] > 0:
			set_font_size(&"font_size", kind[0], kind[2])
	for kind: Array in [[&"ErrorLabel", &"error", _c.error], [&"WarningLabel", &"warning", _c.warning], [&"SuccessLabel", &"ok", _c.ok]]:
		set_stylebox(&"normal", kind[0], SignBox.new(kind[1], kind[2], default_font.get_height(default_font_size)))
	for name: StringName in [&"PanelTitle", &"PageTitle", &"AppName"]:
		set_font(&"font", name, CoypuLook.font(true))
	for name: StringName in [&"ValueLabel", &"ValueNumber"]:
		set_type_variation(name, &"Label")
		set_color(&"font_color", name, _c.ink)
		set_stylebox(&"normal", name, _box(_c.sunken, _c.sunken, [1, 1, 1, 1], [8, 5]))
	set_font(&"font", &"ValueNumber", CoypuLook.font(true))
	# A value that only moves, in a row of words: no ground of its own.
	set_type_variation(&"ReadoutValue", &"Label")
	set_color(&"font_color", &"ReadoutValue", _c.ink)
	set_font(&"font", &"ReadoutValue", CoypuLook.font(true))
	# The left column of a drawing: the name of a row, and the lines of its values.
	for kind: Array in [
		[&"RowHeading", _c.ink, CoypuLook.font(true), CoypuTokens.SIZE_LABEL], [&"RowValue", _c.ink, CoypuLook.font(true), CoypuTokens.SIZE_TEXT],
		[&"RowName", _c.ink, CoypuLook.font(), CoypuTokens.SIZE_LABEL], [&"RowUnit", _c.ink_soft, CoypuLook.font(), CoypuTokens.SIZE_LABEL],
		[&"RowSymbol", _c.ink_soft, CoypuLook.italic(), CoypuTokens.SIZE_LABEL],
	]:
		set_type_variation(kind[0], &"Label")
		set_color(&"font_color", kind[0], kind[1])
		set_font(&"font", kind[0], kind[2])
		set_font_size(&"font_size", kind[0], kind[3])
	# The words beside a value stand on the line of its first row of text.
	for kind: Array in [[&"RowLabel", _c.ink], [&"SymbolLabel", _c.ink_soft], [&"UnitLabel", _c.ink_soft]]:
		var beside := StyleBoxEmpty.new()
		beside.content_margin_top = 6
		beside.content_margin_bottom = 6
		set_type_variation(kind[0], &"Label")
		set_color(&"font_color", kind[0], kind[1])
		set_stylebox(&"normal", kind[0], beside)
	set_font(&"font", &"SymbolLabel", CoypuLook.italic())


func _panels() -> void:
	set_stylebox(&"panel", &"PanelContainer", _box(_c.surface, _c.line, [1, 1, 1, 1], [10, 8]))
	for kind: Array in [
		[&"DockPanel", _c.surface, _c.line_strong, [1, 1, 1, 1], [0, 0], 0], [&"DockHeader", _c.surface, _c.line, [0, 0, 0, 1], [12, 6], 0],
		[&"RibbonBar", _c.sunken, _c.line_strong, [0, 0, 0, 1], [8, 4] if floating else [0, 0], 0], [&"StatusBar", _c.sunken, _c.line_strong, [0, 1, 0, 0], [12, 3], 0],
		[&"HeaderBar", _c.surface, _c.line, [0, 0, 0, 1], [14, 0], 0],
		[&"TimelinePill", _c.surface, _c.line_strong, [1, 1, 1, 1], [0, 0], 0],
		[&"FieldPanel", _c.surface, _c.line_strong, [1, 1, 1, 1], [8, 6], CoypuTokens.RADIUS_CONTROL],
	]:
		set_type_variation(kind[0], &"PanelContainer")
		set_stylebox(&"panel", kind[0], _box(kind[1], kind[2], kind[3], kind[4], kind[5]))
	set_type_variation(&"HeaderBarCompact", &"PanelContainer")
	set_stylebox(&"panel", &"HeaderBarCompact", StyleBoxEmpty.new())
	set_type_variation(&"RibbonLine", &"MarginContainer")
	for side: Array in [["left", 12], ["right", 12], ["top", 4], ["bottom", 4]]:
		set_constant("margin_" + side[0], &"RibbonLine", side[1])
	if floating:
		for kind: Array in [[&"DockPanel", 12], [&"RibbonBar", 12], [&"TimelinePill", 16]]:
			var card := get_stylebox(&"panel", kind[0]) as StyleBoxFlat
			card.set_border_width_all(1)
			card.set_corner_radius_all(kind[1])
			_shade(card, 10)


func _buttons() -> void:
	for kind: StringName in [&"Button", &"OptionButton"]:
		_ink(kind, _c.ink)
		set_stylebox(&"normal", kind, _box(_c.surface, _c.line_strong, [1, 1, 1, 1], [14, 6]))
		set_stylebox(&"hover", kind, _box(_c.hover, _c.line_strong, [1, 1, 1, 1], [14, 6]))
		for state: StringName in [&"pressed", &"hover_pressed"]:
			set_stylebox(state, kind, _box(_c.soft, _c.accent, [1, 1, 1, 1], [14, 6]))
		set_stylebox(&"disabled", kind, _box(_c.surface, _c.line, [1, 1, 1, 1], [14, 6]))
		set_stylebox(&"focus", kind, _focus())
	set_constant(&"h_separation", &"Button", 8)
	set_constant(&"icon_max_width", &"Button", 20 if floating else 18)
	set_constant(&"modulate_arrow", &"OptionButton", 1)
	set_constant(&"arrow_margin", &"OptionButton", 8)

	set_type_variation(&"RibbonButton", &"Button")
	for state: StringName in [&"normal", &"disabled"]:
		set_stylebox(state, &"RibbonButton", _box(Color.TRANSPARENT, Color.TRANSPARENT, [], [7, 5]))
	set_stylebox(&"hover", &"RibbonButton", _box(_c.hover, _c.hover, [], [7, 5]))
	for state: StringName in [&"pressed", &"hover_pressed"]:
		set_stylebox(state, &"RibbonButton", _box(_c.soft, _c.accent, [1, 1, 1, 1], [7, 5]))
		for part: String in ["font", "icon"]:
			set_color("%s_%s_color" % [part, state], &"RibbonButton", _c.ink)
	set_stylebox(&"focus", &"RibbonButton", _focus())
	set_constant(&"h_separation", &"RibbonButton", 4)
	set_constant(&"icon_max_width", &"RibbonButton", 20 if floating else 18)
	set_font_size(&"font_size", &"RibbonButton", CoypuTokens.SIZE_LABEL)

	_ribbon_parts()

	set_type_variation(&"PrimaryButton", &"Button")
	_ink(&"PrimaryButton", _c.on_fill)
	set_font(&"font", &"PrimaryButton", CoypuLook.font(true))
	set_stylebox(&"normal", &"PrimaryButton", _box(_c.fill, _c.fill, [], [16, 6]))
	set_stylebox(&"hover", &"PrimaryButton", _box(_c.fill.darkened(0.14), _c.fill, [], [16, 6]))
	for state: StringName in [&"pressed", &"hover_pressed"]:
		set_stylebox(state, &"PrimaryButton", _box(_c.fill.darkened(0.28), _c.fill, [], [16, 6]))
	set_stylebox(&"focus", &"PrimaryButton", _focus(_c.ink))

	set_color(&"font_color", &"LinkButton", _c.accent)
	set_stylebox(&"focus", &"LinkButton", _focus())
	for state: StringName in [&"font_focus_color", &"font_hover_color", &"font_pressed_color", &"font_hover_pressed_color"]:
		set_color(state, &"LinkButton", _c.accent)


## The header's tabs and buttons, the arrow of a split command, and the cameras side by side over the 3D view (T-347).
func _ribbon_parts() -> void:
	set_type_variation(&"RibbonTab", &"Button")
	_ink(&"RibbonTab", _c.ink_soft)
	set_color(&"font_hover_color", &"RibbonTab", _c.ink)
	for state: StringName in [&"normal", &"hover", &"disabled"]:
		set_stylebox(state, &"RibbonTab", _box(Color.TRANSPARENT, Color.TRANSPARENT, [0, 3, 0, 3], [12, 11], 0))
	for state: StringName in [&"pressed", &"hover_pressed"]:
		set_stylebox(state, &"RibbonTab", _box(Color.TRANSPARENT, _c.accent, [0, 0, 0, 3], [12, 11], 0))
		set_color("font_%s_color" % state, &"RibbonTab", _c.ink)
	set_stylebox(&"focus", &"RibbonTab", _focus())

	set_type_variation(&"RibbonArrow", &"RibbonButton")
	for state: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled"]:
		var narrow := get_stylebox(state, &"RibbonButton").duplicate() as StyleBoxFlat
		narrow.content_margin_left = 2
		narrow.content_margin_right = 4
		set_stylebox(state, &"RibbonArrow", narrow)

	set_type_variation(&"HeaderButton", &"Button")
	for state: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled"]:
		var square := get_stylebox(state, &"Button").duplicate() as StyleBoxFlat
		square.set_content_margin_all(6)
		set_stylebox(state, &"HeaderButton", square)

	# The field of the header that opens the command field (T-352) looks like a field.
	set_type_variation(&"SearchButton", &"Button")
	for state: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled"]:
		set_stylebox(state, &"SearchButton", _box(_c.surface, _c.line_strong if state == &"normal" else _c.accent, [1, 1, 1, 1], [8, 5]))
	for state: StringName in [&"font_color", &"font_hover_color", &"font_pressed_color", &"font_hover_pressed_color", &"font_focus_color"]:
		set_color(state, &"SearchButton", _c.ink_soft)
	set_type_variation(&"CommandPanel", &"PanelContainer")
	set_stylebox(&"panel", &"CommandPanel", _box(_c.surface, _c.line_strong, [1, 1, 1, 1], [1, 1], CoypuTokens.RADIUS_FLOATING))

	set_type_variation(&"SegmentButton", &"Button")
	set_font_size(&"font_size", &"SegmentButton", CoypuTokens.SIZE_LABEL)
	for state: StringName in [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled"]:
		var part := get_stylebox(state, &"Button").duplicate() as StyleBoxFlat
		part.content_margin_left = 10
		part.content_margin_right = 10
		part.set_corner_radius_all(0)
		set_stylebox(state, &"SegmentButton", part)


func _ticks() -> void:
	for kind: StringName in [&"CheckBox", &"CheckButton"]:
		_ink(kind, _c.ink)
		for state: StringName in [&"normal", &"pressed", &"disabled"]:
			set_stylebox(state, kind, _box(Color.TRANSPARENT, Color.TRANSPARENT, [], [4, 4]))
		for state: StringName in [&"hover", &"hover_pressed"]:
			set_stylebox(state, kind, _box(_c.hover, _c.hover, [], [4, 4]))
		set_stylebox(&"focus", kind, _focus())
	set_color(&"checkbox_checked_color", &"CheckBox", _c.accent)
	set_color(&"checkbox_unchecked_color", &"CheckBox", _c.line_strong)
	set_constant(&"h_separation", &"CheckBox", 8)
	for state: String in ["", "_disabled"]:
		set_icon("checked" + state, &"CheckBox", load(_SHELL_ICONS + "check_on.svg"))
		set_icon("unchecked" + state, &"CheckBox", load(_SHELL_ICONS + "check_off.svg"))
		# The box's own colour tints these, so they are the light drawing in every look.
		set_icon("radio_checked" + state, &"CheckBox", load(_SHELL_ICONS + "radio_on_paper.svg"))
		set_icon("radio_unchecked" + state, &"CheckBox", load(_SHELL_ICONS + "radio_off_paper.svg"))
	# A menu tints nothing, so its marks are drawn in the look's own colours.
	var ring := '<circle cx="8" cy="8" r="6.25" fill="none" stroke="#%s" stroke-width="1.5"/>'
	var tick := '<rect x="1.75" y="1.75" width="12.5" height="12.5" rx="2" fill="none" stroke="#%s" stroke-width="1.5"/>'
	var edge: String = _c.ink_soft.to_html(false)
	var chosen: String = _c.accent.to_html(false)
	set_icon(&"radio_unchecked", &"PopupMenu", CoypuTokens.drawing(ring % edge, 16))
	set_icon(&"radio_checked", &"PopupMenu", CoypuTokens.drawing(ring % chosen + '<circle cx="8" cy="8" r="3" fill="#%s"/>' % chosen, 16))
	set_icon(&"unchecked", &"PopupMenu", CoypuTokens.drawing(tick % edge, 16))
	set_icon(&"checked", &"PopupMenu", CoypuTokens.drawing(tick % chosen
			+ '<path d="M4.5 8.25l2.5 2.5 4.5-5.25" fill="none" stroke="#%s" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>' % chosen, 16))


func _fields() -> void:
	for kind: StringName in [&"LineEdit", &"TextEdit"]:
		set_stylebox(&"normal", kind, _box(_c.surface, _c.line_strong, [1, 1, 1, 1], [8, 5]))
		set_stylebox(&"focus", kind, _box(_c.surface, _c.accent, [1, 1, 1, 1], [8, 5]))
		set_stylebox(&"read_only", kind, _box(_c.sunken, _c.line, [1, 1, 1, 1], [8, 5]))
		set_color(&"font_color", kind, _c.ink)
		set_color(&"caret_color", kind, _c.ink)
		set_color(&"font_selected_color", kind, _c.on_fill)
		set_color(&"selection_color", kind, _c.fill)
		set_color(&"font_placeholder_color", kind, _c.ink_soft)
	set_color(&"font_uneditable_color", &"LineEdit", _c.ink_soft)
	set_type_variation(&"NumberEdit", &"LineEdit")
	set_font(&"font", &"NumberEdit", CoypuLook.font(true))
	set_color(&"font_readonly_color", &"TextEdit", _c.ink_soft)
	set_color(&"clear_button_color", &"LineEdit", _c.ink_soft)
	set_color(&"clear_button_color_pressed", &"LineEdit", _c.ink)
	for arrow: String in ["up", "down"]:
		for state: String in ["", "_hover", "_pressed"]:
			set_color("%s%s_icon_modulate" % [arrow, state], &"SpinBox", _c.ink)
		set_color(arrow + "_disabled_icon_modulate", &"SpinBox", _c.ink_soft)
		set_stylebox(arrow + "_background", &"SpinBox", _plain(Color.TRANSPARENT))
		set_stylebox(arrow + "_background_hovered", &"SpinBox", _plain(_c.hover))
		set_stylebox(arrow + "_background_pressed", &"SpinBox", _plain(_c.soft))
	for part: StringName in [&"field_and_buttons_separator", &"up_down_buttons_separator"]:
		set_stylebox(part, &"SpinBox", _plain(_c.line_strong))


func _sliders() -> void:
	set_stylebox(&"slider", &"HSlider", _box(_c.line, _c.line, [], [0, 2]))
	set_stylebox(&"grabber_area", &"HSlider", _box(_c.accent, _c.accent, [], [0, 2]))
	set_stylebox(&"grabber_area_highlight", &"HSlider", _box(_c.accent, _c.accent, [], [0, 2]))
	set_stylebox(&"focus", &"HSlider", _focus())
	set_constant(&"center_grabber", &"HSlider", 1)
	for part: Array in [[&"grabber", _c.accent], [&"grabber_disabled", _c.ink_soft]]:
		set_icon(part[0], &"HSlider", CoypuTokens.drawing('<circle cx="9" cy="9" r="8" fill="#%s"/>' % part[1].to_html(false), 18))
	# A slider draws no focus of its own, so its handle under the pointer or with the keyboard is a ring (T-362).
	set_icon(&"grabber_highlight", &"HSlider", CoypuTokens.drawing(
			'<circle cx="9" cy="9" r="7.5" fill="#%s" stroke="#%s" stroke-width="2"/><circle cx="9" cy="9" r="4" fill="#%s"/>'
			% [_c.surface.to_html(false), _c.accent.to_html(false), _c.accent.to_html(false)], 18))
	for kind: StringName in [&"VScrollBar", &"HScrollBar"]:
		for part: Array in [
			[&"scroll", Color.TRANSPARENT], [&"scroll_focus", Color.TRANSPARENT], [&"grabber", _c.line_strong], [&"grabber_highlight", _c.ink_soft],
			[&"grabber_pressed", _c.accent],
		]:
			set_stylebox(part[0], kind, _box(part[1], part[1], [], [4, 4]))
	for kind: StringName in [&"HSeparator", &"VSeparator"]:
		var line := StyleBoxLine.new()
		line.color = _c.line
		line.vertical = kind == &"VSeparator"
		set_stylebox(&"separator", kind, line)
	set_constant(&"separation", &"HSeparator", 8)
	set_constant(&"separation", &"VSeparator", 10)


func _windows() -> void:
	set_stylebox(&"panel", &"PopupMenu", _box(_c.surface, _c.line_strong, [1, 1, 1, 1], [4, 4], CoypuTokens.RADIUS_FLOATING))
	var hover := _plain(_c.soft)
	hover.set_corner_radius_all(CoypuTokens.RADIUS_CONTROL)
	set_stylebox(&"hover", &"PopupMenu", hover)
	for state: StringName in [&"font_color", &"font_hover_color"]:
		set_color(state, &"PopupMenu", _c.ink)
	for state: StringName in [&"font_disabled_color", &"font_separator_color", &"font_accelerator_color"]:
		set_color(state, &"PopupMenu", _c.ink_soft)
	set_constant(&"v_separation", &"PopupMenu", 6)
	set_stylebox(&"panel", &"PopupPanel", _box(_c.surface, _c.line_strong, [1, 1, 1, 1], [4, 4], CoypuTokens.RADIUS_FLOATING))
	set_stylebox(&"panel", &"TooltipPanel", _box(_c.ink, _c.ink, [1, 1, 1, 1], [10, 6], CoypuTokens.RADIUS_FLOATING))
	set_color(&"font_color", &"TooltipLabel", _c.surface)
	set_font_size(&"font_size", &"TooltipLabel", CoypuTokens.SIZE_LABEL)
	set_stylebox(&"panel", &"AcceptDialog", _box(_c.surface, _c.surface, [], [16, 12], 0))
	for bar: Array in [[&"embedded_border", _c.hover], [&"embedded_unfocused_border", _c.sunken]]:
		var frame := _box(bar[1], bar[1], [1, _TITLE_BAR_PX, 1, 1], [], 0)
		frame.set_expand_margin_all(1)
		frame.expand_margin_top = _TITLE_BAR_PX
		_shade(frame, 12)
		set_stylebox(bar[0], &"Window", frame)
	set_color(&"title_color", &"Window", _c.ink)
	set_font(&"title_font", &"Window", CoypuLook.font(true))
	set_font_size(&"title_font_size", &"Window", CoypuTokens.SIZE_VALUE)
	set_constant(&"title_height", &"Window", _TITLE_BAR_PX)
	set_constant(&"resize_margin", &"Window", 4)
	set_constant(&"title_outline_size", &"Window", 0)
	for part: Array in [[&"close", _c.ink_soft], [&"close_pressed", _c.ink]]:
		var cross := '<path d="M4 4l8 8M12 4l-8 8" stroke="#%s" stroke-width="1.75" stroke-linecap="round"/>' % part[1].to_html(false)
		set_icon(part[0], &"Window", CoypuTokens.drawing(cross, 16))


func _lists() -> void:
	set_stylebox(&"panel", &"Tree", StyleBoxEmpty.new())
	var chosen := _plain(_c.soft)
	chosen.set_corner_radius_all(CoypuTokens.RADIUS_CONTROL)
	var chosen_focus := chosen.duplicate() as StyleBoxFlat
	chosen_focus.set_border_width_all(2)
	chosen_focus.border_color = _c.accent
	var hovered := chosen.duplicate() as StyleBoxFlat
	hovered.bg_color = _c.hover
	for state: StringName in [&"selected", &"hovered_selected"]:
		set_stylebox(state, &"Tree", chosen)
		set_stylebox(state, &"ItemList", chosen)
	set_stylebox(&"selected_focus", &"Tree", chosen_focus)
	set_stylebox(&"focus", &"Tree", _focus())
	set_stylebox(&"hovered", &"Tree", hovered)
	set_color(&"font_color", &"Tree", _c.ink)
	set_color(&"font_selected_color", &"Tree", _c.ink)
	set_type_variation(&"OutdatedTree", &"Tree")
	set_color(&"font_color", &"OutdatedTree", _c.ink_soft)
	set_color(&"font_hovered_color", &"Tree", _c.ink)
	set_color(&"font_hovered_selected_color", &"Tree", _c.ink)
	set_color(&"title_button_color", &"Tree", _c.ink)
	set_font(&"title_button_font", &"Tree", CoypuLook.font(true))
	set_font_size(&"title_button_font_size", &"Tree", CoypuTokens.SIZE_LABEL)
	set_constant(&"draw_guides", &"Tree", 0)
	set_stylebox(&"button_hover", &"Tree", _box(_c.hover, _c.hover, [0, 0, 0, 0], [2, 1]))
	set_stylebox(&"button_pressed", &"Tree", _box(_c.soft, _c.soft, [0, 0, 0, 0], [2, 1]))
	set_stylebox(&"title_button_normal", &"Tree", _box(_c.surface, _c.line_strong, [0, 0, 0, 1], [4, 4], 0))
	for state: StringName in [&"title_button_hover", &"title_button_pressed"]:
		set_stylebox(state, &"Tree", _box(_c.hover, _c.line_strong, [0, 0, 0, 1], [4, 4], 0))

	set_stylebox(&"panel", &"ItemList", _box(_c.surface, _c.surface, [], [8, 4], 0))
	for state: StringName in [&"selected_focus", &"hovered_selected_focus"]:
		set_stylebox(state, &"ItemList", chosen)
	set_stylebox(&"hovered", &"ItemList", hovered)
	set_stylebox(&"focus", &"ItemList", _focus())
	set_stylebox(&"cursor", &"ItemList", _focus())
	set_stylebox(&"cursor_unfocused", &"ItemList", StyleBoxEmpty.new())
	for state: StringName in [&"font_color", &"font_selected_color", &"font_hovered_color", &"font_hovered_selected_color"]:
		set_color(state, &"ItemList", _c.ink)
	set_color(&"font_disabled_color", &"ItemList", _c.ink_soft)
	# The pages of the settings (T-363), with the boxes of the list above.
	set_type_variation(&"PageList", &"ItemList")
	set_stylebox(&"panel", &"PageList", _box(_c.sunken, _c.sunken, [], [4, 8], 0))
	set_constant(&"v_separation", &"PageList", 12)
	set_color(&"guide_color", &"PageList", Color.TRANSPARENT)
	for state: StringName in [&"selected", &"selected_focus", &"hovered", &"hovered_selected", &"hovered_selected_focus"]:
		var ground := get_stylebox(state, &"ItemList").duplicate() as StyleBoxFlat
		ground.content_margin_left = 10
		set_stylebox(state, &"PageList", ground)
	set_type_variation(&"SampleCard", &"PanelContainer")
	set_stylebox(&"panel", &"SampleCard", _box(_c.surface, _c.line, [1, 1, 1, 1], [12, 10]))


func _tabs() -> void:
	for part: StringName in [&"panel", &"tabbar_background"]:
		set_stylebox(part, &"TabContainer", StyleBoxEmpty.new())
	var chosen := _box(Color.TRANSPARENT, _c.accent, [0, 0, 0, 2], [10, 2], 0)
	var other := _box(Color.TRANSPARENT, Color.TRANSPARENT, [], [10, 2], 0)
	for kind: StringName in [&"TabContainer", &"TabBar"]:
		set_stylebox(&"tab_selected", kind, chosen)
		for state: StringName in [&"tab_unselected", &"tab_hovered", &"tab_disabled"]:
			set_stylebox(state, kind, other)
		set_stylebox(&"tab_focus", kind, _focus())
		set_color(&"font_selected_color", kind, _c.ink)
		set_color(&"font_hovered_color", kind, _c.ink)
		set_color(&"font_unselected_color", kind, _c.ink_soft)
		set_color(&"font_disabled_color", kind, _c.ink_soft)


	# The tabs under the 3D view share their row with the transport, so they are as high as its buttons.
	set_type_variation(&"BottomTabs", &"TabContainer")
	set_stylebox(&"tab_selected", &"BottomTabs", _box(Color.TRANSPARENT, _c.accent, [0, 0, 0, 2], [10, 7], 0))
	for state: StringName in [&"tab_unselected", &"tab_hovered", &"tab_disabled"]:
		set_stylebox(state, &"BottomTabs", _box(Color.TRANSPARENT, Color.TRANSPARENT, [], [10, 7], 0))


## The colours of the panels that draw themselves. Each reads them by its own type, see the `_COLOURS` of its script for what a name means.
func _drawings() -> void:
	set_type_variation(&"ProfilePanel", &"Control")
	set_type_variation(&"TimelineScrub", &"Control")
	set_type_variation(&"LayersPanel", &"VBoxContainer")
	var values := {
		&"ProfilePanel": CoypuLook.profile(_c, palette),
		&"TimelineScrub": CoypuLook.timeline(_c, palette),
		&"LayersPanel": {&"dimmed": _c.ink_soft, &"swatch_outline": _c.line_strong, &"warning": _c.warning},
		&"InspectorPanel": {&"caption": _c.ink, &"error": _c.error, &"danger": _c.error},
		&"DiagnosticsLegend": {&"card": Color(_c.surface, 0.94), &"ink": _c.ink, &"caption": _c.ink_soft},
	}
	for name: StringName in _c:
		set_color(name, &"CoypuLook", _c[name])
	for kind: StringName in values:
		for name: StringName in values[kind]:
			set_color(name, kind, values[kind][name])
	set_font(&"group", &"LayersPanel", CoypuLook.font(true))
	set_constant(&"row_gap", &"InspectorPanel", 8)


func _ink(kind: StringName, ink: Color) -> void:
	for state: String in ["", "_hover", "_pressed", "_hover_pressed", "_focus"]:
		set_color("font%s_color" % state, kind, ink)
		set_color("icon%s_color" % (state if state else "_normal"), kind, ink)
	set_color(&"font_disabled_color", kind, _c.ink_soft)
	set_color(&"icon_disabled_color", kind, _c.ink_soft)


## A box with its `edges` as left, top, right, bottom, and its `inner` margins as across, down. An empty list leaves the engine's default.
static func _box(ground: Color, edge: Color, edges: Array, inner: Array, radius := CoypuTokens.RADIUS_CONTROL) -> StyleBoxFlat:
	var made := _plain(ground)
	made.border_color = edge
	made.set_corner_radius_all(radius)
	for side in edges.size():
		made.set_border_width(side, edges[side])
	if not inner.is_empty():
		made.content_margin_left = inner[0]
		made.content_margin_right = inner[0]
		made.content_margin_top = inner[1]
		made.content_margin_bottom = inner[1]
	return made


static func _plain(ground: Color) -> StyleBoxFlat:
	var made := StyleBoxFlat.new()
	made.bg_color = ground
	return made


## The visible focus: Godot draws it over the control, so it has no ground.
func _focus(edge: Color = _c.accent) -> StyleBoxFlat:
	return CoypuTokens.frame(edge)


static func _shade(box: StyleBoxFlat, size: int) -> void:
	box.shadow_color = Color(Color.BLACK, 0.2)
	box.shadow_size = size
	box.shadow_offset = Vector2(0.0, 3.0)

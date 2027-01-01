class_name DrawDistanceBox
extends VBoxContainer
## The Drawing distance block of the settings (T-340): for each mode of looking a choice of near, medium and far, and the distance itself
## in metres, which can be any. A choice is kept in [UserSettings] at once and shows in the view at once. A typed distance counts when it is
## whole, on Enter or on leaving the field, so the numbers passed on the way to it never do; the field then shows the distance that holds.

var _settings: UserSettings
var _choices := {}  # mode -> OptionButton
var _fields := {}  # mode -> NumberField


func _init() -> void:
	name = "DrawDistance"
	add_theme_constant_override(&"separation", 8)
	var heading := Label.new()
	heading.text = tr("Drawing distance")
	heading.theme_type_variation = &"PanelTitle"
	add_child(heading)
	var grid := GridContainer.new()
	grid.columns = 3
	grid.add_theme_constant_override(&"h_separation", 16)
	grid.add_theme_constant_override(&"v_separation", 8)
	add_child(grid)
	for mode in DrawDistance.MODES:
		_add_mode(grid, mode)
	var note := Label.new()
	note.theme_type_variation = &"HintLabel"
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.custom_minimum_size = Vector2(520, 0)
	note.text = tr("How far the land, the track and the objects are drawn before they fade into haze, from %s to %s m. A shorter distance is easier on the computer. Cables, names, trees and buildings follow it.") % [
		Fmt.count(DrawDistance.LEAST_M, true), Fmt.count(DrawDistance.MOST_M, true)]
	add_child(note)


func bind(settings: UserSettings) -> void:
	_settings = settings
	refresh()


## Shows the settings as they are now.
func refresh() -> void:
	if _settings == null:
		return
	for mode in DrawDistance.MODES:
		_show(mode)


func choice(mode: StringName) -> OptionButton:
	return _choices[mode]


func field(mode: StringName) -> NumberField:
	return _fields[mode]


func _add_mode(grid: GridContainer, mode: StringName) -> void:
	var label := Label.new()
	label.text = tr("Table in VR") if mode == DrawDistance.TABLE else DrawDistance.mode_name(mode)
	grid.add_child(label)
	var choice_here := OptionButton.new()
	choice_here.name = String(mode).to_pascal_case() + "Preset"
	choice_here.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for preset in DrawDistance.PRESETS:
		choice_here.add_item(DrawDistance.preset_name(preset))
	choice_here.add_item(tr("Own distance"))
	choice_here.set_item_disabled(DrawDistance.PRESETS.size(), true)
	choice_here.item_selected.connect(func(index: int) -> void: _keep(mode, DrawDistance.PRESETS[index]))
	grid.add_child(choice_here)
	_choices[mode] = choice_here
	var row := HBoxContainer.new()
	var metres := NumberField.new()
	metres.name = String(mode).to_pascal_case() + "Metres"
	metres.minimum = DrawDistance.LEAST_M
	metres.maximum = DrawDistance.MOST_M
	metres.arrow_step = 500.0
	metres.display_decimals = 0
	metres.custom_minimum_size = Vector2(110, 0)
	metres.keep_editing_on_text_submit = true
	metres.text_submitted.connect(func(_text: String) -> void: _take_typed(mode))
	metres.focus_exited.connect(_take_typed.bind(mode))
	row.add_child(metres)
	var unit := Label.new()
	unit.text = tr("m")
	row.add_child(unit)
	grid.add_child(row)
	_fields[mode] = metres


## Takes what the field of `mode` holds: a number outside the range as the nearest one in it, and what is no number not at all.
func _take_typed(mode: StringName) -> void:
	if _settings == null:
		return
	var typed: NumberField = _fields[mode]
	if typed.is_number():
		_keep(mode, NumberField.plain(typed.text).to_float())
	else:
		_show(mode)


func _keep(mode: StringName, metres: float) -> void:
	if _settings == null:
		return
	if DrawDistance.clamp_m(metres) != _settings.draw_distance_m(mode):
		_settings.set_draw_distance_m(mode, metres)
		_settings.save()
	_show(mode)


func _show(mode: StringName) -> void:
	(_fields[mode] as NumberField).set_value(_settings.draw_distance_m(mode))
	_mark(mode)


func _mark(mode: StringName) -> void:
	var at := DrawDistance.PRESETS.find(_settings.draw_distance_m(mode))
	(_choices[mode] as OptionButton).select(at if at >= 0 else DrawDistance.PRESETS.size())

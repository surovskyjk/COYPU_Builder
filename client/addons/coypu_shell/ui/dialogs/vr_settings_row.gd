class_name VrSettingsRow
extends VBoxContainer
## The choices of VR in the settings (T-313, contract 6): the same ones the panel in VR has, kept in the `xr` section of [UserSettings].
## A choice is kept at once, and a change made in VR shows here the next time the dialog opens.

const TURNS: Array[int] = [15, 30, 45, 0]  # 0 is the smooth turn

var _settings: UserSettings
var _hand := OptionButton.new()
var _posture := OptionButton.new()
var _turn := OptionButton.new()
var _text := OptionButton.new()
var _closest := OptionButton.new()
var _edge := CheckBox.new()
var _vignette := CheckBox.new()
var _labels := CheckBox.new()
var _models := CheckBox.new()


func _init() -> void:
	name = "Vr"
	add_theme_constant_override(&"separation", 8)
	var heading := Label.new()
	heading.text = tr("VR")
	heading.theme_type_variation = &"PanelTitle"
	add_child(heading)
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 16)
	grid.add_theme_constant_override(&"v_separation", 8)
	add_child(grid)
	_choice(grid, _hand, "Hand", tr("Pointing hand"), [tr("Right", "hand"), tr("Left", "hand")])
	_choice(grid, _posture, "Posture", tr("Posture"), [tr("Standing"), tr("Sitting: the eyes are raised to standing height")])
	_choice(grid, _turn, "Turn", tr("Turning with the stick"),
			[tr("By %s°") % Fmt.count(15), tr("By %s°") % Fmt.count(30), tr("By %s°") % Fmt.count(45), tr("Smoothly")])
	_choice(grid, _text, "TextSize", tr("Text size"), [tr("Normal"), tr("Large"), tr("Very large")])
	var scales: Array = UserSettings.TABLE_CLOSEST_CHOICES.map(func(choice: int) -> String: return tr("1:%s") % Fmt.count(choice))
	_choice(grid, _closest, "TableClosest", tr("Closest scale of the model on the table"), scales)
	for box: Array in [[_edge, "TableEdge", tr("End the model exactly at the table's edge")],
			[_vignette, "Vignette", tr("Darken the edges of the view while the motion speeds up or slows down")],
			[_labels, "Labels", tr("Always show what each button does")],
			[_models, "Models", tr("Use the headset's own models of the controllers when it offers them")]]:
		(box[0] as CheckBox).name = box[1]
		(box[0] as CheckBox).text = box[2]
		(box[0] as CheckBox).toggled.connect(func(_on: bool) -> void: _keep())
		add_child(box[0])


func bind(settings: UserSettings) -> void:
	_settings = settings
	refresh()


## Shows the settings as they are now.
func refresh() -> void:
	if _settings == null:
		return
	_hand.select(1 if _settings.xr_flag(&"left_handed") else 0)
	_posture.select(1 if _settings.xr_flag(&"seated") else 0)
	_turn.select(TURNS.find(0 if _settings.xr_smooth_turn() else _settings.xr_snap_deg()))
	_text.select(maxi(UserSettings.XR_TEXT_SCALES.find(_settings.xr_text_scale()), 0))
	_closest.select(UserSettings.TABLE_CLOSEST_CHOICES.find(_settings.table_closest()))
	_edge.set_pressed_no_signal(_settings.xr_flag(&"table_edge"))
	_vignette.set_pressed_no_signal(_settings.xr_vignette())
	_labels.set_pressed_no_signal(_settings.xr_flag(&"labels"))
	_models.set_pressed_no_signal(_settings.xr_flag(&"runtime_models"))


func _choice(grid: GridContainer, button: OptionButton, button_name: String, caption: String, items: Array) -> void:
	var label := Label.new()
	label.text = caption
	grid.add_child(label)
	button.name = button_name
	button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for item: String in items:
		button.add_item(item)
	button.item_selected.connect(func(_index: int) -> void: _keep())
	grid.add_child(button)


func _keep() -> void:
	if _settings == null:
		return
	# Read first: each setter tells the panel in VR, and the row shows again what was chosen only when all are set.
	var turn := TURNS[_turn.selected]
	var closest := UserSettings.TABLE_CLOSEST_CHOICES[_closest.selected]
	var size_factor := UserSettings.XR_TEXT_SCALES[_text.selected]
	var flags := {&"left_handed": _hand.selected == 1, &"seated": _posture.selected == 1, &"labels": _labels.button_pressed,
		&"runtime_models": _models.button_pressed, &"table_edge": _edge.button_pressed}
	_settings.set_xr_smooth_turn(turn == 0)
	if turn > 0:
		_settings.set_xr_snap_deg(turn)
	_settings.set_xr_text_scale(size_factor)
	_settings.set_table_closest(closest)
	_settings.set_xr_vignette(_vignette.button_pressed)
	for flag: StringName in flags:
		_settings.set_xr_flag(flag, flags[flag])
	_settings.save()
